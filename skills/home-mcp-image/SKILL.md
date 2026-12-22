---
name: home-mcp-image
description: Draw or edit images through a home-mcp gateway (image_generate, image_edit, local_image_generate) and save them as local files. Covers uploading references, polling jobs, quotas, retries without double billing, batches, prompts. Use for 画图 / 生图 / 改图 / 封面插画 via home-mcp.
---

# home-mcp Image

The home-mcp gateway puts image providers behind one MCP endpoint. The gateway's owner chooses the provider and the model
in its WebUI; a caller cannot choose them. Every image tool draws one image per call, as a background job.

To send the result to a Matrix room instead of saving a file, use `mcp-image-send`. When the gateway itself needs repair, use
`home-mcp-ops`.

| File | Read when |
| --- | --- |
| `scripts/hmcp.py` | Uploading, drawing or downloading from a shell. Run it without arguments for its usage |
| `references/prompting.md` | Writing prompts: ratio, room for a title, hands and props, edit or text only, checking results |
| `references/local-comfyui.md` | Drawing with the gateway's own ComfyUI (`local_image_generate`) |

## Before the first image

An image from `image_generate` or `image_edit` can cost the user money, and every call draws a new one. Unless the user
has already said, ask:

- what the images are for, and how many candidates of each;
- which quality, and whether cost matters;
- which reference pictures may be uploaded. They are sent to the image provider.

## Connect and check

- **Address.** The default is `http://127.0.0.1:8787/mcp`. Set `MCP_URL` for a gateway elsewhere.
- **Check.** `python scripts/hmcp.py health` is free. It lists the enabled modules and the sizes, qualities and formats
  they accept. A tool that is missing belongs to a module that is off.
- **Token.** Set `MCP_GATEWAY_TOKEN` if the gateway needs one. `POLICY_DENIED` with "anonymous caller" means it does: ask
  the user for it. Never write a token to a repository, a document or a log.
- **A gateway that does not answer** may be stopped. Ask before starting, restarting or reconfiguring it: other clients may
  be using it.

## Script or MCP tools

If the gateway is connected as an MCP server, its tools can be called directly. Use the script when a local file is
involved: an upload needs the whole picture as base64, which does not belong in a conversation, and a download has to
reach the disk.

```sh
python scripts/hmcp.py generate out/cover-01.png --prompt-file=cover.txt --ratio=16:9
python scripts/hmcp.py upload reference.png                                  # prints art_...
python scripts/hmcp.py generate out/cover-02.png --prompt-file=edit.txt --ref=art_...
```

Next to each image the script writes `<out>.json`: the request, job, artifact, model and time taken.

## How the tools behave

| Tool | Behaviour |
| --- | --- |
| `image_generate` | Text to image. Returns `status: accepted` and a `job_id` |
| `image_edit` | The same, from uploaded pictures (`image_artifact_ids`, 4 at most by default) and a prompt |
| `local_image_generate` | Text to image in the gateway's ComfyUI. The same job flow |
| `artifact_upload_image` | Base64 png / jpeg / webp in, artifact id out. The only way to give a reference: no paths, no URLs |
| `job_status` | The job. Poll until `polling.terminal` is true, then read `job.artifact_ids`, or `error_code` and `error_message` |
| `artifact_get` | Metadata and a signed `download_url`, valid for 5 minutes by default. `metadata.model` is the model that drew the image |

- **One at a time.** By default a caller may run one image job at once. Run a batch in sequence, not in parallel.
- **`n` must be 1.** For four candidates, make four calls.
- **`accepted` is not success.** A provider failure appears only in the job.
- **Edit inputs are smaller than uploads.** By default 10 MB per picture and 20 MB together, while an upload may be 50 MB.
- **Gateways up to 0.2.2** hold an `image_edit` call open until the picture is done, instead of returning `accepted`. The
  script handles both.

## Errors

| Error | Meaning | Do |
| --- | --- | --- |
| `RATE_LIMITED`, "… concurrent job limit exceeded" | Another image job is running | Wait, then submit again (the script does) |
| `RATE_LIMITED`, "rate limit exceeded" | The caller's quota is used up: 20 images per tool in 24 hours by default | Stop the batch and tell the user. The script exits with 3 |
| `RATE_LIMITED`, "image provider …" | The provider's own limit | Wait a minute or more |
| `PROVIDER_UNAVAILABLE`, `PROVIDER_TIMEOUT` | The provider failed or was too slow. It may have billed the image | Retry a few times at most, a minute apart (`--retries=N`) |
| `PROVIDER_UNAVAILABLE`, "not allowlisted" or "exceeds max size" | A gateway setting refuses the finished picture | Don't retry: each try is billed and lost. Tell the user |
| `INVALID_ARGUMENT`, `POLICY_DENIED`, `PROVIDER_REJECTED` | The request, the permission or the prompt | Don't retry; fix it |

**Never submit again just because a connection dropped.** The job goes on in the gateway, and a second submission is a
second image. With a job id, run `status <job id>`. Without one (the script exits with 4), tell the user, who can check
the provider's usage page.

## Batches

- **Say the scale first:** how many images, roughly how long, and the cost if the user cares. Expect one to two minutes per
  image. Look at the first result before drawing the rest.
- **Make it resumable.** Write a small script in the workspace that calls `hmcp.py generate` for each image. Skip files
  that exist, never reuse a number, and stop on exit codes 3 and 4.
- **Check every result.** The script flags a wrong ratio. Then look at the picture at full size: hands, held objects, text,
  faces. An exit code of 0 says nothing about the picture.
- **Keep the prompt history.** When a prompt changes, note which candidates came before the change and which must not be
  used.
- **After stopping a run,** check the last job with `status`: it is still running in the gateway.
