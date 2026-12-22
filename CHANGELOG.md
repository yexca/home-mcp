# Changelog

## Unreleased

- Changed `image_edit` to return `accepted` with a `job_id`, like `image_generate`. Poll `job_status` for the result. `mcp-image-send` handles both the new and the old behavior.
- Renamed `mcp_python_skills/` to `skills/` and added the `home-mcp-image` skill, which draws and edits images from a shell and saves them as local files. Copies of `mcp-image-send` already installed in agent workspaces are not affected.
- Added the `home-mcp-ops` skill for checking, repairing, upgrading and backing up a gateway.
- Added a LAN open access switch. Requests without a token act as the configured caller only from local network addresses. Existing `unauthenticated_caller` configurations stay on.
- Added optional deletion of expired artifact files, off by default.
- Quota is returned when a request fails because of the provider or the gateway, and `job_status` signs download links on every call.
- Fixed the gateway reporting the version of its first start after an upgrade. The version now comes from `pyproject.toml`, and `server.version` in YAML or saved settings is ignored.
- Fixed SQLite errors under concurrent requests.
- Fixed revoked high-risk tools and unused Matrix accounts staying active after saving. Reserved agent names and duplicate tokens are now rejected.
- Denied, invalid and unknown tool calls are now audited, and denied calls no longer take a job slot.
- Reworked the WebUI around one draft shared by all pages, with validation before saving, confirmation dialogs, and a warm neutral theme.

## v0.2.2 - Runtime and documentation refresh

- Refreshed user-facing README files and ignore rules for the current local runtime layout.
- Updated runtime version metadata, Docker Compose image tagging, image download User-Agent, and packaged MCP skill metadata to `0.2.2`.

## v0.2.1 - Agent configuration fragments

- Switched normal runtime configuration to ignored YAML under `config/config.yaml`.
- Moved per-agent secrets into `config/agent/config.agent.<name>.yaml` fragments managed by WebUI or direct YAML edits.
- Docker Compose now mounts the whole `config/` directory read-write.
- Updated runtime version metadata, Docker Compose image tagging, and image download User-Agent to `0.2.1`.

## v0.2.0 - Matrix agent configuration

- Added Matrix caller/account mapping for multi-agent sender tokens.
- Added a helper script to register Matrix-capable agents without committing secrets.
- Allowed empty Matrix room allowlists to mean all rooms are permitted.
- Updated Docker Compose image tagging to `yexca/home-mcp-gateway:0.2.0`.
- Updated runtime version metadata and image download User-Agent to `0.2.0`.

## v0.1.0 - MVP

- Added dynamic module manifest discovery for enabled modules.
- Added a provider factory entry point for image providers while keeping `image_generate` and `image_edit` schemas stable.
- Added Phase 6 regression coverage for dummy module extension.
- Added Dockerfile, Docker Compose, health checks, volume mounts, and compose runtime config.
- Added module extension notes and release hardening checklist.
