"""Vendor renderers — turn validated intent ops into vendor-specific CLI.

The LLM never authors a single CLI line. NAPI-Write owns the templates,
keyed by (vendor, op verb). Each renderer returns an ordered list of
device-targeted command bundles:

    [
      RenderedBundle(hostname="PAR-PE_VPN-01", vendor="cisco_iosxr",
                     commands=("conf t", "interface ...", "...", "commit")),
      ...
    ]

Phase 4 sim driver applies the bundles in order; v3 NSO/vManage takes the
same bundles and runs them through the controller's transactional API.
"""

from src.napi.write.renderer.base import RenderedBundle, RenderingError, render
from src.napi.write.renderer.registry import VENDOR_RENDERERS

__all__ = ["RenderedBundle", "RenderingError", "VENDOR_RENDERERS", "render"]
