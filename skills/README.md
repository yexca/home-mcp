# Agent Skills

Skills that teach an agent to use this gateway. Each directory is one self-contained skill: a `SKILL.md`, and the scripts
and references it names. The scripts need Python 3.10 or newer and nothing else.

| Skill | Purpose | Written for |
| --- | --- | --- |
| [`home-mcp-image`](home-mcp-image/SKILL.md) | Draw or edit images and save them as local files | Any agent with a shell, such as Claude Code or Codex |
| [`home-mcp-ops`](home-mcp-ops/SKILL.md) | Check, repair, configure, upgrade and back up a gateway | Whoever looks after the gateway |
| [`mcp-image-send`](mcp-image-send/SKILL.md) | Draw or edit images and send them to a Matrix room | ZeroClaw agents |

The skills are versioned with the gateway. When tool names, payloads, error messages, job behavior or Matrix policy
change, update the affected skill in the same commit.

This repository is public. Keep tokens, room ids, personal paths and private project names out of the skills.

## Install

Copy or link the skill's directory into the place where the agent looks for skills, and keep its name. For Claude Code:

```powershell
Copy-Item -Recurse .\skills\home-mcp-image "$HOME\.claude\skills\home-mcp-image"
```

The two image skills read the same variables:

| Variable | `home-mcp-image` | `mcp-image-send` |
| --- | --- | --- |
| `MCP_URL` | Default `http://127.0.0.1:8787/mcp` | Default `http://host.docker.internal:8787/mcp` |
| `MCP_GATEWAY_TOKEN` | Only if the gateway needs a token | Required |

## mcp-image-send In ZeroClaw

The skill:

- submits image generation or edit jobs to the gateway,
- polls `job_status` with a finite `max_wait_seconds`,
- sends the finished image with the gateway's `matrix_send_image`,
- optionally saves debug copies into `/zeroclaw-data/workspace/imgs` when `download_copy=true`.

The helper sends Matrix images itself. It does not return Matrix image markers such as
`[IMAGE:/zeroclaw-data/workspace/imgs/...png]`, and the LLM should not output a marker after success.

`room_id` is required in the payload unless `MATRIX_DEFAULT_ROOM_ID` is set in the agent environment. The gateway's policy
must allow the room.

ZeroClaw loads skills from `skills/<skill-name>/` in each agent workspace. Copy the package into every agent that should
use it:

```powershell
Copy-Item -Recurse -Force `
  .\skills\mcp-image-send `
  .\docker_new_6\instances\agent1\workspace\skills\mcp-image-send
```

To leave the tests out of the runtime workspace, copy only `SKILL.md` and `mcp_image_send.py`.

The helper also reads:

- `MATRIX_DEFAULT_ROOM_ID`, an optional fallback room
- `ZEROCLAW_AGENT_WORKSPACE`, default `/zeroclaw-data/workspace`

Each agent should use its own `MCP_GATEWAY_TOKEN`. The gateway resolves the caller from that token and selects the Matrix
account and access token on the server side. Skills and LLMs should not read, store, or pass a Matrix `access_token` or a
`matrix_account`.

The agent's container needs `python3`. If the image does not include it, add it before using this skill.
