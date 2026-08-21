"""Cisco IOS-XE loud-stub renderer.

The IOS-XE CLI grammar differs from IOS-XR — IOS-XE uses `configure terminal`,
not `configure exclusive`, and `commit confirmed 3-minute` is IOS-XR-only.
Pushing IOS-XR text to a real IOS-XE device would fail at the parser. To
prevent silent wrong-CLI, this renderer raises explicitly until v3 builds
the real templates.
"""

from __future__ import annotations

from typing import Any

from src.napi.write.renderer.base import RenderingError


def render(op: dict[str, Any], hostname: str, interface: str | None) -> list[str]:
    raise RenderingError(
        intent_id=op.get("intent_id", "unknown"),
        op_idx=0,
        reason=(
            f"cisco_iosxe renderer not implemented in v2; {hostname} is "
            f"IOS-XE and op {op.get('op')!r} would have rendered IOS-XR "
            "syntax. Wait for v3 IOS-XE templates or switch this device to "
            "a managed-NSO path."
        ),
    )
