"""Check five installed AstrBot codecs with synthetic users and loopback-only transports."""
from __future__ import annotations

import argparse
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import importlib.metadata
import inspect
import json
import os
from pathlib import Path
import sys
import unittest

from .run import ROOT, production_digest, revision


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve()
    try:
        sdk = importlib.metadata.version("astrbot")
    except importlib.metadata.PackageNotFoundError:
        parser.error("Install AstrBot 4.30.5 in a separate test environment.")
    # Use the target's real host fixture, with the same external test driver for both runs.
    sys.path.insert(0, str(repo / "tests"))
    with open(os.devnull, "w") as sink, redirect_stderr(sink), redirect_stdout(sink):
        import test_webui_host as host
        if host.Main is None or not Path(inspect.getfile(host.Main)).resolve().is_relative_to(repo):
            raise RuntimeError("AstrBot unavailable or mixed host revisions")
        # The host fixture may modify sys.path. Pin the evaluator after loading it.
        sys.path.insert(0, str(ROOT / "tests"))
        import test_platform_transport_host as driver
        if Path(driver.__file__).resolve() != (ROOT / "tests/test_platform_transport_host.py").resolve():
            raise RuntimeError("unexpected platform transport evaluator")
        rows = []
        for name in unittest.defaultTestLoader.getTestCaseNames(driver.TransportTests):
            result = unittest.TestResult()
            driver.TransportTests(name).run(result)
            rows.append({"id": name.removeprefix("test_"), "passed": result.wasSuccessful()
                         and not result.skipped, "error": bool(result.errors or result.skipped)})
    digest = hashlib.sha256()
    for path in sorted((repo / "adapters/astrbot").glob("*.py")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    print(json.dumps({
        "revision": revision(repo), "production_sha256": production_digest(repo),
        "adapter_sha256": digest.hexdigest(), "astrbot": sdk, "transport": "local",
        "evaluator_sha256": hashlib.sha256(Path(driver.__file__).read_bytes()).hexdigest(),
        "total": len(rows), "passed": sum(row["passed"] for row in rows), "rows": rows,
    }, indent=2))
    return int(any(row["error"] for row in rows))


if __name__ == "__main__":
    sys.exit(main())
