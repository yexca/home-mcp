# Upgrade, back up, restore

Commands use the names in the repository's `docker-compose.yml`: container `home-mcp-gateway`, service `home-mcp`, image
`yexca/home-mcp-gateway:<version>`. `gateway_db.py` stands for the full way to run it, as in SKILL.md:

```sh
docker exec -i home-mcp-gateway python - <command> < scripts/gateway_db.py
```

## Upgrade

Building does not touch the running gateway. Only step 6 interrupts it, for a few seconds.

1. **Find the right folder.** Run compose where the container was created. In another checkout or worktree, `./artifacts` is
   another folder, and the gateway would start empty.

   ```sh
   docker inspect home-mcp-gateway --format "{{index .Config.Labels \"com.docker.compose.project.working_dir\"}}"
   ```

2. **Read `CHANGELOG.md`** for the versions in between, and tell the user what changes for them. Then update the checkout.
   Its `config/` is mounted into the running container, and a changed workflow in `config/comfyui/` is used at once.
3. **Keep the old image.** A build takes over its tag. Use the tag that the container runs, shown by `docker ps`:

   ```sh
   docker tag yexca/home-mcp-gateway:<version> yexca/home-mcp-gateway:rollback-<date>
   ```

4. **Build:** `docker compose build`.
5. **Back up the database:** `gateway_db.py backup`. It must print `integrity ok`. The copy is in `artifacts/backups/`.
6. **Wait for a quiet moment, then switch.** `gateway_db.py jobs` must print `0 unfinished`. Then, right away:

   ```sh
   docker compose up -d
   ```

7. **Check:**
   - `docker ps` shows the container as healthy (it can take half a minute);
   - `readyz` shows the same modules enabled as before;
   - `failures` shows nothing new, and a free call such as `health_check` works from a client;
   - the user can log in to the WebUI.

Tell the user that the quota counters started again from zero, and which rollback image and backup exist. Delete old ones
only when they ask.

## Restart only

Do step 6 with `docker compose restart`. That is enough for a module switch. A change in `.env` or `docker-compose.yml` needs
`docker compose up -d`, because a restart keeps the old environment.

The compose file sets no restart policy, so the container stays stopped after the computer or Docker restarts. Start it with
`docker compose up -d`.

## Roll back

```sh
docker tag yexca/home-mcp-gateway:rollback-<date> yexca/home-mcp-gateway:<version>
docker compose up -d --no-build
```

`<version>` is the tag in `docker-compose.yml`. Keep the current database at first: upgrades only add tables, which an older
version ignores. Restore the backup only if the older version does not start with it, or the settings are damaged.

## Restore a backup

This loses every setting, job and artifact record since the backup, so ask first. The files in `artifacts/` stay, but newer ones
can no longer be found by id.

1. `docker compose stop`
2. In `artifacts/`, move `metadata.sqlite3` away, together with `metadata.sqlite3-wal` and `metadata.sqlite3-shm` if they exist.
   A leftover `-wal` file from the old database would damage the restored one.
3. Copy the backup to `artifacts/metadata.sqlite3`.
4. `docker compose up -d`, then check as in step 7.

## What a full backup needs

- the database, by `gateway_db.py backup`: settings, tokens, providers, jobs, artifact records;
- the other folders in `artifacts/`: the images and audio themselves;
- `config/` with your own workflow files, and `.env` with the login key.

A copy of `metadata.sqlite3` alone, taken while the gateway runs, can miss the latest changes: they are still in the `-wal` file.
