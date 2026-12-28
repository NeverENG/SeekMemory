"""Compare actual SDK streaming through loopback HTTP without injecting delivery callbacks."""
from __future__ import annotations

import argparse
import importlib.util
import inspect
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


def run(repo: Path) -> dict:
    """Keep the same HTTP fixtures and checks when selecting an older plugin."""
    sys.path.insert(0, str(repo / "tests"))
    spec = importlib.util.spec_from_file_location("transport", ROOT / "tests" / "test_platform_transport_host.py")
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    if not fixture.host.Main or not Path(inspect.getfile(fixture.host.Main)).resolve().is_relative_to(repo):
        raise RuntimeError("requires AstrBot SDK and the selected plugin")
    failed = []
    total = 0
    for platform in ("telegram", "qq", "webhook"):
        for scenario in ("normal", "late", "cancel", "reject", "failure", "mismatch",
                         *fixture.RACES, *fixture.DISPLAY_CASES):
            class Probe(fixture.TransportTests):
                async def runTest(self):
                    await self.verify_stream(platform, scenario, 1)

            result = Probe().run()
            if result.errors or result.skipped:
                raise RuntimeError("transport fixture failed: " + platform + "/" + scenario)
            if result.failures:
                failed.append(platform + "/" + scenario)
            total += 1
    return dict(passed=total - len(failed), total=total, failed=failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    print(json.dumps(run(parser.parse_args().root.resolve()), ensure_ascii=False))
