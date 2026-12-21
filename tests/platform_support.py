"""Platform capabilities that differ between CI and local Windows runs."""

from __future__ import annotations

import unittest
from pathlib import Path


def symlink_or_skip(test: unittest.TestCase, link: Path, target: Path) -> None:
    """Create a symlink, or skip when the OS forbids it.

    Windows without SeCreateSymbolicLinkPrivilege raises WinError 1314. The production
    code still rejects symlinks on every platform, so skipping keeps the suite honest
    instead of failing on a capability this machine does not have.
    """
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError) as exc:
        test.skipTest(f"symlink creation is unavailable: {exc}")
