# Architecture

`home_mcp_gateway` is a single-process, modular Python gateway. It exposes MCP
tools over HTTP, applies authentication and policy checks in one place, and
keeps external provider details behind module adapters.

## Runtime Layers

| Layer | Package | Responsibility |
| --- | --- | --- |
| Application | `app/` | Load settings, open SQLite, build core services, register tools, start HTTP server. |
| Transport | `transport/` | Serve `/`, `/webui/`, `/admin/api/*`, `/healthz`, `/readyz`, `/mcp`, `/mcp/messages`, and `/artifacts/{id}`. |
| Tool system | `tools/` | Register tool definitions, validate input schemas, dispatch handlers, normalize success/failure results. |
| Core services | `core/` | Artifacts, jobs, audit events, caller policy, rate limits, management settings, LLM catalog, database migrations, stable errors. |
| Modules | `modules/` | Domain logic and tool registration for optional capabilities. |
| Providers | `modules/*/providers/` | HTTP adapters for external image, TTS, Matrix, and printer services. |

## Startup Flow

1. `app.main.build_services()` loads settings with `app.config.load_settings()`.
2. SQLite is opened through `core.db.connect_database()`, which applies schema migrations.
3. Management settings and agents are imported from legacy YAML once. The LLM catalog imports a legacy remote image model and resolves selected image provider credentials. `CoreServices` is assembled with artifact, job, policy, audit, rate-limit, management and LLM services.
4. Built-in tools are registered through `tools.builtin.register_builtin_tools()`.
5. Enabled module manifests are discovered by `modules.loader.register_configured_module_tools()`.
6. Jobs left unfinished by the previous process are marked failed, then enabled module startup hooks are run through `modules.loader.run_configured_module_startup_hooks()`.
7. `transport.mcp_server.create_http_server()` creates a `ThreadingHTTPServer`.
8. `main()` starts the artifact cleanup thread. `build_services()` does not, so tests never run it.

The module loader discovers packages under `modules/`, then imports
`modules.<name>.manifest` for each enabled module. A manifest may also expose an
optional startup hook for module-owned maintenance. This keeps application startup independent from individual
module implementations.

## Request Flow

For tool calls, transport parsing ends in `ToolDispatcher.dispatch()`:

1. Generate a request ID.
2. Resolve caller identity from bearer token, trusted metadata, LAN open access, or anonymous fallback.
3. Resolve the `ToolDefinition` from `ToolRegistry`.
4. Validate arguments against the tool input schema.
5. Evaluate policy. A denied call creates no job and takes no concurrency slot.
6. Create a job when the tool has `creates_job=True`.
7. Start an audit event. Calls rejected in steps 3 to 6 are audited as failed too.
8. Build a `RequestContext` and call the tool handler.
9. Extract artifact IDs from the result.
10. Mark the job and audit event as succeeded or failed.
11. Return a stable success or failure dictionary.

Tools may declare a module-owned background handler. In that case the
dispatcher still owns validation, caller resolution, policy, job creation,
audit creation, and failure shaping. After policy passes it calls the
background handler, which returns an `accepted` response quickly.
`core.background.BackgroundTool` provides this handler and runs the work on its
own thread within the module's total timeout. The worker later marks the job and audit event as
succeeded or failed, and callers use `job_status` to observe completion.

Unhandled exceptions are converted to `INTERNAL_ERROR`; stack traces are not
returned to MCP clients.

## Transport Protocols

The gateway supports three call shapes:

- WebUI and admin:
  - `GET /` redirects to `/webui/`.
  - `GET /webui/` serves the static local configuration UI.
  - `GET /admin/api/status` returns admin-only runtime, configuration, and environment status.
  - `GET /admin/api/auth` exposes management login/dev mode availability.
  - `POST /admin/api/config` saves configuration fields and agents to SQLite.
  - `GET /admin/api/llm` lists configured providers/models without API keys.
  - `POST /admin/api/llm/providers/save`, `/providers/delete`, `/discover` and `/models/save` manage providers, fetch remote models and save selected models/tags.
- HTTP health/readiness:
  - `GET /healthz`
  - `GET /readyz`
- MCP JSON-RPC:
  - `POST /mcp` with `initialize`, `ping`, `tools/list`, or `tools/call`.
- MCP SSE:
  - `GET /mcp` opens an SSE stream and returns an `endpoint` event.
  - `POST /mcp/messages?sessionId=...` sends JSON-RPC messages for that stream.
- Simple compatibility JSON:
  - `POST /mcp` with `{"method":"tools/list"}`.
  - `POST /mcp` with `{"tool":"health_check","arguments":{}}`.

Artifact files are served by `GET /artifacts/{artifact_id}`. Requests with a
Bearer token use the same ownership/grant checks as `artifact_get`; requests
without Bearer must include a valid short-lived `expires` and `signature` query
pair from artifact metadata.

Admin API calls require an admin Bearer token. The WebUI writes YAML config
directly under `config/`, which is mounted read-write by Docker Compose.

## Storage Model

SQLite schema version 1 creates:

- `artifacts`: artifact metadata, owner, storage path, hashes, expiry, and source tool/job.
- `jobs`: job status, progress, summaries, errors, and artifact IDs.
- `audit_events`: request audit records with caller, tool, policy decision, status, and errors.
- `caller_artifact_grants`: explicit read grants from artifact to caller.

The physical artifact root is `settings.artifacts.root`. Files are committed
under kind-specific directories such as `images/YYYY/MM/` and `audio/YYYY/MM/`.
Temporary writes go through `tmp/*.part` before metadata is inserted.

### SQLite Connections And Threads

Every HTTP request runs on its own thread, and requests share a few long-lived
connections. `core.db.connect_database()` returns a `SerializedConnection`, a
`sqlite3.Connection` that one thread uses at a time:

- `with conn:` holds the connection for the whole block, so transactions from
  different threads cannot mix. `BEGIN IMMEDIATE` inside the block works.
- Outside a block, a statement that opens a transaction holds the connection
  until `commit()` or `rollback()` on the same thread. Prefer `with conn:`. If a
  thread never finishes its transaction, others get `OperationalError` after 60
  seconds.
- Queries read all rows before returning, so `fetchone()` and `fetchall()` are
  safe on any thread. Use `LIMIT` for large results.

Do not run provider calls or file I/O inside `with conn:`; they block every
request that uses the same connection. Background workers open their own
connection and close it when they finish. SQLite serializes writes between
connections and waits up to `database.busy_timeout_ms`.

### Expired Artifact Cleanup

`artifacts.retention_days` sets `expires_at` for new artifacts, and expired
artifacts can no longer be read. Their files stay on disk unless
`artifacts.cleanup_enabled` is `true`. The default is `false`. A missing key or
any value other than the boolean `true` also means off. While it is off, startup
logs one line with the number and total size of expired files.

`core.artifact_cleanup.ArtifactCleaner` runs a round at startup and every 10
minutes, and reads the current settings each time, so the switch needs no
restart. A round:

- Selects artifacts that expired more than one hour ago, in batches of 100. The
  hour protects inputs that a job opened just before expiry.
- Deletes each file, then sets `deleted_at` for the batch in one short
  transaction. Records are kept, and reading them returns `ARTIFACT_NOT_FOUND`.
- Marks records whose file is already missing.
- Deletes only regular files that pass `ArtifactStore.safe_path()` and sit under
  a kind directory. It does not follow links. Files that fail are logged, left
  unmarked, and retried in the next round.

Jobs and audit events are not cleaned up.

## Artifact Access

An artifact is readable when:

- The caller owns it.
- The caller is an admin and has `shared_artifact_read: true`.
- A non-expired `caller_artifact_grants` read grant exists.

`ArtifactStore.safe_path()` resolves paths under the configured artifact root
and rejects escaped paths before opening files.

## Risk And Policy

Each tool has a `risk_level` of `low`, `medium`, or `high`.

- Anonymous callers are denied unless the tool is in `policy.anonymous_allowed_tools`.
- `health_check` is always allowed.
- Admin callers are allowed after module-specific allowlist checks.
- `job_status` and `artifact_get` defer ownership checks to the backing stores.
- High-risk tools require explicit `policy.high_risk_allowed_callers`.
- Matrix room IDs and printer IDs are checked against allowlists before provider calls.
- Medium and low tools follow `policy.default_allow` for non-admin callers.
