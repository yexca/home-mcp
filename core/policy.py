from __future__ import annotations

import os
from dataclasses import dataclass
from ipaddress import IPv6Address, ip_address, ip_network
from typing import Any

from core.errors import GatewayError, POLICY_DENIED

DEFAULT_LAN_CALLER = "host_assistant"
# Listed explicitly: ipaddress.is_private also covers documentation and reserved ranges,
# and its definition differs between Python versions.
LAN_NETWORKS = tuple(
    ip_network(network)
    for network in (
        "127.0.0.0/8", "::1/128",  # loopback
        "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7",  # private
        "169.254.0.0/16", "fe80::/10",  # link-local
        "100.64.0.0/10",  # shared address space, used by Tailscale and similar overlays
    )
)


def is_lan_address(remote_addr: str | None) -> bool:
    """Whether a connection's peer address is local. Unknown addresses are not."""
    try:
        address = ip_address(remote_addr or "")
    except ValueError:
        return False
    if isinstance(address, IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return any(address in network for network in LAN_NETWORKS)


def lan_open_access_enabled(policy: dict[str, Any]) -> bool:
    """Effective state of policy.lan_open_access.

    Configurations saved before this switch existed have no value for it. They keep their
    behavior: a configured unauthenticated_caller already meant open access.
    """
    value = policy.get("lan_open_access")
    if value is None or value == "":
        return bool(policy.get("unauthenticated_caller"))
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def lan_caller_id(policy: dict[str, Any]) -> str:
    """Caller used for LAN requests without credentials while open access is on."""
    return str(policy.get("unauthenticated_caller") or DEFAULT_LAN_CALLER)


def caller_token(spec: dict[str, Any]) -> str:
    return spec.get("token") or os.getenv(spec.get("token_env") or "") or ""


@dataclass(frozen=True, slots=True)
class CallerIdentity:
    caller_id: str
    role: str = "anonymous"
    shared_artifact_read: bool = False

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    action: str
    reason: str
    matched_rules: tuple[str, ...] = ()

    @property
    def allowed(self) -> bool:
        return self.action == "allow"


class PolicyEngine:
    def __init__(self, settings: Any):
        self.settings = settings

    def resolve_caller(
        self,
        authorization: str | None = None,
        trusted_connection_metadata: dict[str, Any] | None = None,
        remote_addr: str | None = None,
    ) -> CallerIdentity:
        token = None
        if authorization and authorization.lower().startswith("bearer "):
            token = authorization[7:].strip()
        if token:
            for caller_id, spec in self.settings.callers.items():
                expected = caller_token(spec)
                if expected and token == expected:
                    return self._configured_caller(caller_id)
        if trusted_connection_metadata and trusted_connection_metadata.get("caller") in self.settings.callers:
            return self._configured_caller(trusted_connection_metadata["caller"])
        # LAN open access applies only without an Authorization header, so a wrong token never
        # gains access. remote_addr is the socket peer; forwarding headers are not trusted.
        policy = self.settings.policy
        if not authorization and lan_open_access_enabled(policy) and is_lan_address(remote_addr):
            caller_id = lan_caller_id(policy)
            if caller_id in self.settings.callers:
                return self._configured_caller(caller_id)
        return CallerIdentity("anonymous", role="anonymous", shared_artifact_read=False)

    def _configured_caller(self, caller_id: str) -> CallerIdentity:
        spec = self.settings.callers[caller_id]
        return CallerIdentity(
            caller_id=caller_id,
            role=spec.get("role", "role_play"),
            shared_artifact_read=bool(spec.get("shared_artifact_read", False)),
        )

    def evaluate(
        self,
        *,
        caller: CallerIdentity,
        tool_name: str,
        risk_level: str,
        arguments: dict[str, Any],
    ) -> PolicyDecision:
        anonymous_allowed = set(self.settings.policy.get("anonymous_allowed_tools", []))
        if caller.caller_id == "anonymous" and tool_name not in anonymous_allowed:
            return PolicyDecision("deny", "anonymous caller is not allowed for this tool", ("anonymous",))
        if tool_name in {"matrix_send_text", "matrix_send_audio", "matrix_send_image"}:
            allowed_rooms = _matrix_allowed_rooms(self.settings)
            room_id = arguments.get("room_id")
            if not isinstance(room_id, str) or (allowed_rooms and room_id not in allowed_rooms):
                return PolicyDecision("deny", "matrix room is not allowlisted", ("matrix_room",))
        if tool_name == "printer_print_file":
            allowed_printers = set(
                self.settings.policy.get("allowed_printers", [])
                or self.settings.modules.get("printer", {}).get("allowed_printers", [])
            )
            printer_id = arguments.get("printer_id")
            if not isinstance(printer_id, str) or printer_id not in allowed_printers:
                return PolicyDecision("deny", "printer is not allowlisted", ("printer",))
        if tool_name == "health_check":
            return PolicyDecision("allow", "health checks are always allowed", ("health_check",))
        if caller.is_admin:
            return PolicyDecision("allow", "admin caller", ("admin",))
        if tool_name == "artifact_upload_image":
            return PolicyDecision("allow", "caller owns created artifacts", ("artifact_owner",))
        if tool_name in {"job_status", "artifact_get", "artifact_get_image"}:
            return PolicyDecision("allow", "ownership is checked by the backing store", ("own_or_grant",))
        if risk_level == "high":
            allowed_high_risk = self.settings.policy.get("high_risk_allowed_callers", {})
            caller_allowed_tools = set(allowed_high_risk.get(caller.caller_id, [])) if isinstance(allowed_high_risk, dict) else set()
            if tool_name in caller_allowed_tools:
                return PolicyDecision("allow", "caller is explicitly allowed for high risk tool", ("high_risk_allowlist",))
            return PolicyDecision("deny", "high risk tools require explicit allowlist", ("high_risk_default_deny",))
        default_allow = bool(self.settings.policy.get("default_allow", False))
        action = "allow" if default_allow else "deny"
        reason = "default allow" if default_allow else "default deny"
        return PolicyDecision(action, reason, ("default",))

    def require_allowed(self, decision: PolicyDecision) -> None:
        if not decision.allowed:
            raise GatewayError(POLICY_DENIED, decision.reason, retryable=False)


def _matrix_allowed_rooms(settings: Any) -> set[str]:
    rooms = settings.policy.get("allowed_matrix_rooms")
    if rooms is None:
        rooms = settings.modules.get("matrix", {}).get("allowed_rooms", [])
    if not isinstance(rooms, list):
        return {""}
    return {room for room in rooms if isinstance(room, str) and room}
