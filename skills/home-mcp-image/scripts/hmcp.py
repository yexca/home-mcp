#!/usr/bin/env python3
"""A small client for the home-mcp gateway's image tools (JSON-RPC over HTTP, standard library only).

Usage (Python 3.10+; on Windows run it as `py` if `python` is the Store stub):
  python hmcp.py health
        the gateway's version and modules, and the sizes / qualities / formats its image tools accept (free)
  python hmcp.py upload <image>
        store a local png / jpg / webp in the gateway; prints the artifact id to pass as --ref (free)
  python hmcp.py generate <out.png> (--prompt=<text> | --prompt-file=<file>) [--ref=<artifact id>]... [--local]
                          [--size=] [--quality=] [--format=] [--ratio=16:9] [--retries=0]
                          with --local only: [--negative=] [--seed=] [--style=]
        ONE image, which may be billed. image_generate, or image_edit when there is a --ref, or
        local_image_generate (ComfyUI) with --local. Options left out use the gateway's defaults.
        Waits while another image job is running, polls the job, downloads the result, checks it against --ratio,
        and writes <out>.json (request, job, artifact, model, size, seconds). Never overwrites <out>.
        --retries=N submits again, up to N times, when the image provider fails. Each attempt may be billed.
  python hmcp.py status <job id>
        a job's record, including its artifact ids (use it after stopping a run: the job goes on in the gateway)
  python hmcp.py get <artifact id> <dest>
        download an artifact. Never overwrites <dest>.

Exit codes: 0 done; 1 failed; 2 wrong usage; 3 the caller's image quota is used up, so stop the batch;
4 unknown whether the job was accepted or how it ended, so look before submitting it again.

Environment: MCP_URL (default http://127.0.0.1:8787/mcp); MCP_GATEWAY_TOKEN, the caller token, if the gateway needs one.
"""
from __future__ import annotations

import base64
import http.client
import json
import os
import socket
import struct
import sys
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Callable

DEFAULT_URL = "http://127.0.0.1:8787/mcp"
TERMINAL_STATUSES = {"succeeded", "failed", "canceled"}
IMAGE_TOOLS = ("image_generate", "image_edit", "local_image_generate")
UPLOAD_MIME_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
# HTTPError and URLError are OSErrors. ValueError: the answer was cut off or did not come from the gateway.
NETWORK_ERRORS = (OSError, http.client.HTTPException, ValueError)

# Gateways up to 0.2.2 hold an image_edit call open until the picture is done.
SUBMIT_TIMEOUT_SECONDS = 1800
POLL_SECONDS = 5
POLL_OUTAGE_LIMIT_SECONDS = 300
BUSY_WAIT_SECONDS = 20
BUSY_WAIT_LIMIT_SECONDS = 3600
RETRY_WAIT_SECONDS = 60

# RATE_LIMITED has three causes, told apart by the message: another job is running (wait), the caller's quota
# (waiting is pointless, the window is 24 hours by default), or the image provider's own limit.
BUSY_MARK = "concurrent job limit"
QUOTA_MESSAGE = "rate limit exceeded"
PROVIDER_FAILURES = {"PROVIDER_UNAVAILABLE", "PROVIDER_TIMEOUT", "RATE_LIMITED"}
# Reported as PROVIDER_UNAVAILABLE, but caused by the gateway's settings: every retry would be billed and lost.
SETTING_FAILURES = ("not allowlisted", "exceeds max size")

OPTIONS = ("prompt", "prompt-file", "size", "quality", "format", "ratio", "retries", "negative", "seed", "style")
LOCAL_ONLY = ("negative", "seed", "style")


class Failure(Exception):
    def __init__(self, code: str, message: str, *, exit_code: int = 1, retryable: bool = False) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.exit_code = exit_code
        self.retryable = retryable


def usage(problem: str = "") -> None:
    if problem:
        print(problem, file=sys.stderr)
        sys.exit(2)
    print(__doc__.strip())
    sys.exit(0)


def say(*parts: Any) -> None:
    print(time.strftime("%H:%M:%S"), *parts, flush=True)


def gateway_url() -> str:
    return os.environ.get("MCP_URL") or DEFAULT_URL


def post(method: str, params: dict[str, Any], timeout: float) -> dict[str, Any]:
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    token = os.environ.get("MCP_GATEWAY_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode("utf-8")
    request = urllib.request.Request(gateway_url(), data=body, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        reply = json.loads(response.read().decode("utf-8"))
    if not isinstance(reply, dict) or not isinstance(reply.get("result"), dict):
        raise ValueError(f"not a gateway answer: {json.dumps(reply)[:300]}")
    return reply["result"]


def call(name: str, arguments: dict[str, Any], timeout: float = 60) -> dict[str, Any]:
    """Call a tool and return its own result, with its `ok` / `error` fields."""
    result = post("tools/call", {"name": name, "arguments": arguments}, timeout)
    for item in result.get("content", []):
        if item.get("type") == "text":
            return json.loads(item["text"])
    raise ValueError(f"{name} returned no result")


def call_or_exit(name: str, arguments: dict[str, Any], timeout: float = 60) -> dict[str, Any]:
    """For calls without side effects worth protecting: any problem ends the script."""
    try:
        reply = call(name, arguments, timeout)
    except NETWORK_ERRORS as exc:
        sys.exit(f"{name}: no usable answer from {gateway_url()}: {exc}")
    if not reply.get("ok"):
        error = reply.get("error") or {}
        sys.exit(f"{name}: {error.get('code')}: {error.get('message')}")
    return reply


def heartbeat(label: str, action: Callable[[], Any]) -> Any:
    """Run a blocking request, printing a line every 30 s while it is open."""
    done, start = threading.Event(), time.monotonic()

    def beat() -> None:
        while not done.wait(30):
            say(f"{label}: still waiting, {int(time.monotonic() - start)} s")

    threading.Thread(target=beat, daemon=True).start()
    try:
        return action()
    finally:
        done.set()


def was_not_accepted(exc: Exception) -> bool:
    """Whether a failed submission certainly started no job."""
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code < 500
    return isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, (ConnectionRefusedError, socket.gaierror))


def submit(label: str, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Submit once the gateway has a free slot. Never sends a request again if it may have been accepted."""
    start = time.monotonic()
    while True:
        say(f"{label}: submitting {tool}")
        try:
            reply = heartbeat(label, lambda: call(tool, arguments, SUBMIT_TIMEOUT_SECONDS))
        except NETWORK_ERRORS as exc:
            if was_not_accepted(exc):
                raise Failure("NETWORK", f"{gateway_url()} did not take the request: {exc}") from exc
            raise Failure(
                "OUTCOME_UNKNOWN",
                f"the connection failed after the request was sent ({exc}). The gateway may be drawing the image; "
                "check before submitting it again, or it may be billed twice",
                exit_code=4,
            ) from exc
        error = reply.get("error") or {}
        if error.get("code") != "RATE_LIMITED" or BUSY_MARK not in str(error.get("message")):
            return reply
        if time.monotonic() - start > BUSY_WAIT_LIMIT_SECONDS:
            raise Failure("RATE_LIMITED", f"other image jobs kept the gateway busy for {BUSY_WAIT_LIMIT_SECONDS} s")
        say(f"{label}: another image job is running, waiting {BUSY_WAIT_SECONDS} s")
        time.sleep(BUSY_WAIT_SECONDS)


def poll(job_id: str) -> dict[str, Any]:
    start = last_answer = last_line = time.monotonic()
    while True:
        time.sleep(POLL_SECONDS)
        try:
            reply = call("job_status", {"job_id": job_id})
        except NETWORK_ERRORS as exc:
            reply = {"error": {"code": "NETWORK", "message": str(exc), "retryable": True}}
        now = time.monotonic()
        if reply.get("ok"):
            last_answer = now
            if reply["job"]["status"] in TERMINAL_STATUSES:
                return reply["job"]
        else:
            error = reply.get("error") or {}
            if not error.get("retryable") or now - last_answer > POLL_OUTAGE_LIMIT_SECONDS:
                raise Failure(
                    "OUTCOME_UNKNOWN",
                    f"cannot read {job_id} ({error.get('code')}: {error.get('message')}). It may still be running; "
                    f"check later with: status {job_id}",
                    exit_code=4,
                )
        if now - last_line > 30:
            say(f"{job_id}: running, {int(now - start)} s")
            last_line = now


def failure_from(code: str, message: str) -> Failure:
    if code == "RATE_LIMITED" and message == QUOTA_MESSAGE:
        return Failure(code, "this caller's image quota is used up (Settings in the gateway's WebUI)", exit_code=3)
    retryable = code in PROVIDER_FAILURES and not any(mark in message for mark in SETTING_FAILURES)
    return Failure(code, message, retryable=retryable)


def draw(label: str, tool: str, arguments: dict[str, Any], record: dict[str, Any]) -> str:
    """Run one job to its end and return the artifact id."""
    reply = submit(label, tool, arguments)
    record["job_id"] = reply.get("job_id")
    if not reply.get("ok"):
        error = reply.get("error") or {}
        raise failure_from(str(error.get("code")), str(error.get("message")))
    if reply.get("status") != "accepted":
        return reply["artifact"]["id"]
    say(f"{label}: accepted as {reply['job_id']}")
    job = poll(reply["job_id"])
    if job["status"] != "succeeded":
        raise failure_from(str(job.get("error_code") or job["status"]), str(job.get("error_message")))
    return job["artifact_ids"][0]


def download(artifact_id: str, dest: str) -> dict[str, Any]:
    """Save an artifact and return its metadata. The signed link lasts minutes, so it is used at once."""
    artifact = call_or_exit("artifact_get", {"artifact_id": artifact_id})["artifact"]
    os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
    try:
        with urllib.request.urlopen(artifact["download_url"], timeout=300) as response:
            data = response.read()
    except (OSError, http.client.HTTPException) as exc:
        sys.exit(f"{artifact_id}: download failed: {exc}")
    with open(dest + ".part", "wb") as file:
        file.write(data)
    os.replace(dest + ".part", dest)
    return artifact


def image_size(path: str) -> tuple[int, int] | None:
    """(width, height) of a PNG / JPEG / WebP, or None when it cannot be read."""
    try:
        with open(path, "rb") as file:
            head = file.read(64)
            if head[:8] == b"\x89PNG\r\n\x1a\n":
                return struct.unpack(">II", head[16:24])
            if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
                if head[12:16] == b"VP8X":
                    return 1 + int.from_bytes(head[24:27], "little"), 1 + int.from_bytes(head[27:30], "little")
                if head[12:16] == b"VP8L":
                    bits = int.from_bytes(head[21:25], "little")
                    return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
                if head[12:16] == b"VP8 ":
                    width, height = struct.unpack("<HH", head[26:30])
                    return width & 0x3FFF, height & 0x3FFF
            if head[:2] == b"\xff\xd8":
                file.seek(2)
                while True:
                    marker, length = struct.unpack(">HH", file.read(4))
                    if marker in (0xFFC0, 0xFFC1, 0xFFC2):
                        height, width = struct.unpack(">xHH", file.read(5))
                        return width, height
                    file.seek(length - 2, 1)
    except struct.error:
        pass
    return None


def write_json(path: str, data: dict[str, Any]) -> None:
    with open(path, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=1)


def cmd_health() -> None:
    health = call_or_exit("health_check", {})
    enabled = [name for name, module in health["modules"].items() if module["enabled"]]
    print(f"{health['server']} {health['version']}, enabled modules: {', '.join(enabled) or 'none'}")
    tools = {tool["name"]: tool for tool in post("tools/list", {}, 60)["tools"]}
    print("tools:", ", ".join(sorted(tools)))
    for name in IMAGE_TOOLS:
        if name not in tools:
            print(f"{name}: not offered (its module is off)")
            continue
        properties = tools[name]["inputSchema"]["properties"]
        for key in ("size", "quality", "output_format", "style"):
            if "enum" in properties.get(key, {}):
                print(f"{name} {key}: {', '.join(properties[key]['enum'])} (default {properties[key].get('default')})")


def cmd_upload(path: str) -> None:
    mime_type = UPLOAD_MIME_TYPES.get(os.path.splitext(path)[1].lower())
    if not mime_type:
        usage("upload: png, jpg or webp only")
    try:
        with open(path, "rb") as file:
            data = base64.b64encode(file.read()).decode("ascii")
    except OSError as exc:
        usage(f"upload: {exc}")
    arguments = {"filename": os.path.basename(path), "mime_type": mime_type, "b64_data": data}
    artifact = call_or_exit("artifact_upload_image", arguments, timeout=120)["artifact"]
    print(artifact["id"], artifact["size_bytes"], "bytes", artifact["sha256"])


def build_request(refs: list[str], local: bool, options: dict[str, str]) -> tuple[str, dict[str, Any]]:
    if "prompt-file" in options:
        with open(options["prompt-file"], encoding="utf-8-sig") as file:
            prompt = file.read().strip()
    else:
        prompt = options.get("prompt", "").strip()
    if not prompt:
        usage("generate: --prompt or --prompt-file is needed")
    arguments: dict[str, Any] = {"prompt": prompt}
    names = {"size": "size", "quality": "quality", "format": "output_format"}
    if local:
        if refs:
            usage("generate: --local draws from text only, without --ref")
        tool = "local_image_generate"
        names |= {"negative": "negative_prompt", "style": "style"}
        if "seed" in options:
            arguments["seed"] = int(options["seed"])
    else:
        if any(name in options for name in LOCAL_ONLY):
            usage("generate: --negative, --seed and --style need --local")
        tool = "image_edit" if refs else "image_generate"
        if refs:
            arguments["image_artifact_ids"] = refs
    arguments.update({field: options[name] for name, field in names.items() if name in options})
    return tool, arguments


def cmd_generate(out: str, refs: list[str], local: bool, options: dict[str, str]) -> None:
    if os.path.exists(out):
        usage(f"{out} exists: choose a new name")
    # Everything that can be wrong with the options is found before an image is paid for.
    try:
        tool, arguments = build_request(refs, local, options)
        retries = int(options.get("retries", 0))
        ratio_width, ratio_height = (float(part) for part in options.get("ratio", "1:1").split(":"))
        ratio = ratio_width / ratio_height if "ratio" in options else None
    except (OSError, ValueError, ZeroDivisionError) as exc:
        usage(f"generate: {exc}")

    start = time.monotonic()
    record: dict[str, Any] = {"tool": tool, "request": arguments, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    failed_attempts: list[dict[str, Any]] = []
    while True:
        try:
            artifact_id = draw(out, tool, arguments, record)
            break
        except Failure as failure:
            failed_attempts.append({"job_id": record.get("job_id"), "error": str(failure)})
            if failure.retryable and len(failed_attempts) <= retries:
                say(f"{out}: {failure}. Retry {len(failed_attempts)}/{retries} in {RETRY_WAIT_SECONDS} s")
                time.sleep(RETRY_WAIT_SECONDS)
                continue
            record.update(failed_attempts=failed_attempts, seconds=round(time.monotonic() - start))
            write_json(f"{out}.failed.json", record)
            print(f"{out}: FAILED {failure} (record in {out}.failed.json)", file=sys.stderr)
            sys.exit(failure.exit_code)

    # Recorded before the download: from here on the image exists and must not be drawn again.
    record.update(artifact_id=artifact_id, seconds=round(time.monotonic() - start))
    if failed_attempts:
        record["failed_attempts"] = failed_attempts
    write_json(f"{out}.json", record)
    say(f"{out}: drawn as {artifact_id}. If the download fails, run: get {artifact_id} {out}")
    artifact = download(artifact_id, out)
    size = image_size(out)
    record.update(file=out, size=size, bytes=os.path.getsize(out), sha256=artifact["sha256"])
    # What the gateway reports: the model of a provider image, the seed of a local one.
    record.update({key: artifact["metadata"][key] for key in ("model", "seed") if key in artifact["metadata"]})
    write_json(f"{out}.json", record)
    if not size:
        say(f"{out}: saved, but its size could not be read")
        return
    width, height = size
    flag = f"  <- NOT {options['ratio']} ({width / height:.3f})" if ratio and abs(width / height - ratio) > 0.02 else ""
    say(f"{out}: {width}x{height}, {record['bytes'] / 1048576:.1f} MB in {record['seconds']} s{flag}")


def cmd_get(artifact_id: str, dest: str) -> None:
    if os.path.exists(dest):
        usage(f"{dest} exists: choose a new name")
    artifact = download(artifact_id, dest)
    print(dest, image_size(dest), artifact["sha256"])


def main(argv: list[str]) -> None:
    if not argv or argv[0] in ("-h", "--help"):
        usage()
    command, names, refs, local, options = argv[0], [], [], False, {}
    for argument in argv[1:]:
        key, separator, value = argument[2:].partition("=")
        if not argument.startswith("-"):
            names.append(argument)
        elif argument == "--local":
            local = True
        elif argument.startswith("--ref="):
            refs.append(value)
        elif argument.startswith("--") and separator and key in OPTIONS:
            options[key] = value
        else:
            usage(f"unknown option {argument}; run without arguments for help")
    if command == "generate" and len(names) == 1:
        cmd_generate(names[0], refs, local, options)
        return
    if local or refs or options:
        usage("options are for generate only")
    if command == "health" and not names:
        cmd_health()
    elif command == "upload" and len(names) == 1:
        cmd_upload(names[0])
    elif command == "status" and len(names) == 1:
        print(json.dumps(call_or_exit("job_status", {"job_id": names[0]}), ensure_ascii=False, indent=1))
    elif command == "get" and len(names) == 2:
        cmd_get(names[0], names[1])
    else:
        usage(f"wrong arguments for {command}; run without arguments for help")


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")  # prompts and messages may not fit a Windows console's code page
    main(sys.argv[1:])
