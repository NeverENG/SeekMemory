"""Compare the same completed-key stream at a deliberately reduced byte budget."""
from __future__ import annotations

import argparse
import inspect
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
import weakref


def run(repo: Path, budget: int = 512 * 1024, count: int = 100000) -> None:
    sys.path.insert(0, str(repo))
    from app.runtime import replay_index
    if not Path(inspect.getfile(replay_index)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed revisions")
    factory = getattr(replay_index, "ReceiptWindow", replay_index.ReplayIndex)
    files = weakref.WeakSet()
    create = tempfile.TemporaryFile
    opened = 0

    def track(*args, **kwargs):
        nonlocal opened
        f = create(*args, **kwargs)
        files.add(f)
        opened += 1
        return f

    window = factory(str, str, max_bytes=budget)
    completed = peak = 0
    with patch.object(tempfile, "TemporaryFile", track):
        try:
            for i in range(count):
                window[str(i)] = str(i)
                completed += 1
                if i % 1000 == 0 or i + 1 == count:
                    size = sum(os.fstat(f.fileno()).st_size for f in files if not f.closed)
                    peak = max(peak, size)
                    if size > budget:
                        raise AssertionError("budget exceeded")
                    for j in range(max(0, i - 3000), i + 1, 13):
                        if window.get(str(j)) != str(j):
                            raise AssertionError("lost recent receipt")
        except replay_index.ReplayCapacityError:
            if hasattr(replay_index, "ReceiptWindow"):
                raise
        finally:
            window.close()
    if any(not f.closed for f in files):
        raise AssertionError("scratch file leak")
    print(json.dumps(dict(completed=completed, budget=budget, opened=opened, sampled_peak=peak)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    run(parser.parse_args().repo.resolve())
