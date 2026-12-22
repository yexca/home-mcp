# Errors and their causes

The message matters more than the code. `gateway_db.py failures` lists recent ones. For image calls from the caller's side
(retries, quotas), see `home-mcp-image`.

## The gateway does not answer

| Symptom | Cause and fix |
| --- | --- |
| Connection refused | The container is stopped, for example after a reboot: it has no restart policy. `docker ps -a`, then `docker compose up -d` |
| It stops right after starting | `docker logs` ends with the reason. Often a setting names a file that is gone, such as `workflow_path must exist`: put the file back |
| WebUI: "Set HOME_MCP_LOGIN_KEY …" | The container was created without the key. Put it in `.env`, then `docker compose up -d` |
| WebUI: "cross-origin admin request denied" | A reverse proxy changes the `Host` header. Pass the original one on |
| Works on the host, not from another container | There, `127.0.0.1` is that container itself. Use `http://host.docker.internal:8787/mcp`, or the service name on a shared network |
| All settings are gone | Compose was run in another folder, so it uses another `artifacts/`. See step 1 in `upgrade.md` |

## Access

| Message | Cause and fix |
| --- | --- |
| `anonymous caller is not allowed for this tool` | No token, or a wrong one. Or LAN access without a token is off |
| `default deny` | The caller may not use images or TTS: "Allow authenticated callers to use regular tools" is off |
| `high risk tools require explicit allowlist` | Matrix and printing are granted per caller and tool, on the agent's page |
| `matrix room is not allowlisted`, `printer is not allowlisted` | Add the full room id or the printer id to the allowlist |
| `unknown tool: …` | The module is off, or was turned on without a restart |
| `artifact access denied`, `job access denied` | It belongs to another caller |
| `artifact expired` | Past its lifetime, 30 days by default. It cannot be read again, though the file may still be on the disk |
| `artifact download signature is invalid or expired` | The link is older than 5 minutes. Get a new one with `artifact_get` |

## Limits

| Message | Cause and fix |
| --- | --- |
| `… concurrent job limit exceeded` | Another job is running. `gateway_db.py jobs` shows which |
| `rate limit exceeded` | The caller's quota is used up. Raise it in the settings, or wait for the window to end |
| `… provider rate limit exceeded` | The provider's limit, not the gateway's |

## Providers

| Message | Cause and fix |
| --- | --- |
| `No Remote Image model is configured` | No model is selected under Remote Image |
| `image provider rejected the request` | A wrong key, no credit, an option the model does not know, or a prompt it refuses |
| `image provider is unavailable` | The provider is down or its address is wrong. Try the address from inside the container |
| `provider image URL host is not allowlisted` | The provider returns links to another host. Add it to the "Image download host allowlist". Until then every image is billed and lost |
| `provider image exceeds max size` | Raise the download limit of the image module. Billed and lost in the same way |
| `ComfyUI is unavailable` | Not running, or not reachable from the container |
| `matrix account is not configured` | The caller has no Matrix account: set it on the agent's page |
| `… exceeded the total timeout of … seconds` | The job took longer than the module's total timeout |
| `job was abandoned during gateway restart` | The gateway restarted while the job ran. The provider may have billed it |
| `internal gateway error` | A bug, or a broken database or disk. Look at `docker logs`, and report it with the time and the tool |

**A service on the Docker host** (ComfyUI, TTS, a printer bridge) is not at `127.0.0.1` for a gateway in a container. Use
`http://host.docker.internal:<port>`. For ComfyUI, also add `host.docker.internal` to the "ComfyUI host allowlist". On a Linux
host the service must listen on more than `127.0.0.1`.
