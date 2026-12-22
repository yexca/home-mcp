---
name: home-mcp-ops
description: Run and repair a home-mcp gateway - check its state, find why a tool call fails, change settings, and upgrade, back up, restore or roll back without losing jobs or data. Use for 网关升级 / 备份 / 回滚 / 重启 / 排错, POLICY_DENIED, a missing tool, or a gateway that does not answer.
---

# home-mcp Operations

For whoever looks after a home-mcp gateway. To draw images with one, use `home-mcp-image`.

| File | Read when |
| --- | --- |
| `references/upgrade.md` | Upgrading, restarting, backing up, restoring or rolling back |
| `references/settings.md` | Changing a setting, or a setting seems to be ignored |
| `references/errors.md` | A tool call fails, a tool is missing, or the gateway or its WebUI does not answer |
| `scripts/gateway_db.py` | Listing unfinished jobs or recent failures, and backing up. Run it without arguments for its usage |

## Rules

- **It is probably in use.** Other people and agents share the gateway. Reading its state is fine. Ask before each restart,
  rebuild, stop or settings change, and an earlier yes does not cover the next one.
- **A restart fails every running job,** and the provider may still bill the images. Check for unfinished jobs first.
- **Try things on a copy,** with another port, container name and data folder. Never point a second gateway at the live
  `artifacts/` folder: when it starts, it marks the first one's running jobs as failed.
- **Read the live database only inside the container** (`gateway_db.py`). SQLite's locks do not reach across Docker, so
  opening the file from the host can give wrong data or damage it.
- **Secrets.** The database, its backups, `config/config.yaml` and `.env` hold tokens and API keys in plain text. Don't print,
  commit or send them. Let the user log in to the WebUI and type keys there.
- **Never turn on `HOME_MCP_DEV_MODE`** on a gateway that others can reach: it opens the settings without a login.

## Check its state

These only read. The names are the defaults of the repository's `docker-compose.yml`.

```sh
docker ps -a --filter name=home-mcp-gateway
curl http://127.0.0.1:8787/readyz
docker logs --tail 50 home-mcp-gateway
```

- `readyz` shows for each module whether it is running. A module switched on later stays `false` until the next restart.
- The log shows startup errors and crashes only. For failed calls, list them from the database:

```sh
docker exec -i home-mcp-gateway python - failures 20 < scripts/gateway_db.py
```

```powershell
Get-Content -Raw scripts/gateway_db.py | docker exec -i home-mcp-gateway python - failures 20
```

- **Don't trust a reported version of 0.2.2 or lower.** In `health_check` and the WebUI, gateways up to 0.2.2 show the version
  saved at their first start, even after an upgrade. Compare images instead:
  `docker inspect home-mcp-gateway --format "{{.Image}}"`. Later gateways report the version they run.
