# Settings

## Where a setting lives

At its first start the gateway copies all of `config/*.yaml` into its database. **From then on the database wins, and editing
the YAML has no effect.** A YAML value is used only for a setting that the database does not have yet, such as a new one after
an upgrade.

| Setting | Change it in | Takes effect |
| --- | --- | --- |
| Quotas, limits, policy, callers, agents, module parameters, provider and model | WebUI | On save. Running jobs keep the old values |
| Module on / off | WebUI | After a restart. The header shows that one is pending |
| WebUI login key (`HOME_MCP_LOGIN_KEY`) | `.env` or the shell, never the database | After `docker compose up -d`; a restart is not enough |
| Port on the host | `ports` in `docker-compose.yml` | After `docker compose up -d` |
| Location of the database | `database.path` in YAML | After a restart |
| `server.*` and `artifacts.root` | Nowhere after the first start: the saved values stay | – |
| A ComfyUI workflow | The file itself, in `config/comfyui/` | With the next image |

An agent should describe the change and let the user make it in the WebUI, which needs their login key. The WebUI checks values
before saving; a value written into the database by hand can stop the gateway from starting.

## Who may do what

A request is run as a caller, found by its token. Without a token it is `anonymous`, or the configured caller when LAN access
without a token is on.

| Caller | May use |
| --- | --- |
| `host_assistant` (role `admin`) | Every tool, and everyone's jobs and artifacts |
| Another caller with a token | Uploads, and its own jobs and artifacts. Images and TTS only with "Allow authenticated callers to use regular tools". Matrix and printing only when granted tool by tool |
| `anonymous` | `health_check`, unless more tools are listed |

- **LAN access without a token** can be deliberate. Report it if the port may be reachable from the internet, but don't turn it
  off on your own.
- **A wrong token counts as `anonymous`,** also on the LAN.
- **Each agent needs its own token.** The token decides the Matrix account, the quota and the artifacts it can read.

## Defaults worth knowing

- 20 images per caller in 24 hours, counted separately for generating, editing and local images. 0 means unlimited. The
  counters are in memory: a restart resets them.
- One image job per caller at a time, two in total.
- Images expire after 30 days and can then no longer be read, but the files stay on the disk. "Delete expired files
  automatically" is off; turning it on also deletes, for good, everything that has already expired.
