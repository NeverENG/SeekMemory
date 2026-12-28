"""Measure scratch bytes while the same 20,000 Gateway sessions rotate."""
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


def run(repo: Path, sessions: int = 20000, laps: int = 8) -> None:
    sys.path.insert(0, str(repo))
    from adapters.loopback.session_window import SessionWindow
    if not Path(inspect.getfile(SessionWindow)).resolve().is_relative_to(repo):
        raise RuntimeError("mixed revisions")
    files = weakref.WeakSet()
    create = tempfile.TemporaryFile

    def track(*args, **kwargs):
        f = create(*args, **kwargs)
        files.add(f)
        return f

    store = SessionWindow(capacity=4096)
    with patch.object(tempfile, "TemporaryFile", track):
        for lap in range(laps):
            for i in range(sessions):
                key = f"lane{i}"
                if not store.prepare(key):
                    raise RuntimeError("admission blocked")
                row = store.get(key)
                if row.read_through_seq != lap or row.last_unread_seq != lap:
                    raise RuntimeError("cursor regression")
                row.read_through_seq = row.last_unread_seq = lap + 1
                store.put(row)
            print(json.dumps(dict(lap=lap + 1, resident=store.session_count,
                                  scratch=sum(os.fstat(f.fileno()).st_size for f in files if not f.closed))),
                  flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    run(parser.parse_args().repo.resolve())
