"""Machine-readable loopback contract: versions, capabilities and routes.

This module is the runtime source of truth. ``contract.json`` in the same folder
mirrors it for clients and documentation, and a test keeps the two identical.
"""

from __future__ import annotations

CONTRACT_VERSION = 1
CONTRACT_MIN = 1
CONTRACT_MAX = 1

CAPABILITIES = (
    "runtime_events",
    "runtime_context",
    "capture",
    "recall",
    "persona",
    "status",
    "platforms",
    "extract_plan",
    "extract_commit",
)

# method, path, service method, needs a JSON body
ROUTES: tuple[tuple[str, str, str, bool], ...] = (
    ("POST", "/runtime/events", "runtime_event", True),
    ("POST", "/runtime/context", "runtime_context", True),
    ("POST", "/capture", "capture", True),
    ("POST", "/recall", "recall", True),
    ("GET", "/persona", "persona", False),
    ("POST", "/persona", "persona_write", True),
    ("GET", "/status", "status", False),
    ("GET", "/platforms", "platforms", False),
    ("GET", "/extract/plan", "extract_plan", False),
    ("POST", "/extract/commit", "extract_commit", True),
)


def route_table() -> dict[tuple[str, str], tuple[str, bool]]:
    return {(method, path): (service, body) for method, path, service, body in ROUTES}


def as_document() -> dict:
    """Return the JSON shape published in ``contract.json``."""
    return {
        "contract": {"version": CONTRACT_VERSION, "min": CONTRACT_MIN, "max": CONTRACT_MAX},
        "capabilities": list(CAPABILITIES),
        "routes": [
            {"method": method, "path": path, "service": service, "body": body}
            for method, path, service, body in ROUTES
        ],
    }
