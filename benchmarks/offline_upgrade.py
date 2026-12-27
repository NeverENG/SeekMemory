"""Isolated release CLI benchmark. No network, user settings, real memory or running hosts."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from .delivery import ROOT, _run, plugin_files, preflight


@dataclass(frozen=True)
class Fixture:
    program: Path
    archive: Path
    host: tuple[str, ...]
    original: bytes
    new: bytes


def prepare(folder: Path, gateway: bool = False, *, changes: dict[str, str] | None = None) -> Fixture:
    """A non-executable package that conforms to the published layout."""
    from scripts.release_layout import COMMON_FILES, GATEWAY_FILES, RUNTIME_FILES

    entries = {name: "placeholder" for name in COMMON_FILES | RUNTIME_FILES}
    entries.update(plugin_files())
    if gateway:
        entries.pop("main.py")
        entries.update({name: "placeholder" for name in GATEWAY_FILES})
        entries["adapters/loopback/server.py"] = "raise RuntimeError()"
    entries["persona_seeds/index.json"] = "[]"
    marker = entries["metadata.yaml"]
    original = marker.replace("rc.10", "rc.9").encode()
    program = folder / "private-fixture"
    for name, content in entries.items():
        path = program / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(original if name == "metadata.yaml" else content.encode())
    archive = folder / ("seekmemory-gateway.zip" if gateway else "astrbot_plugin_seekmemory.zip")
    with ZipFile(archive, "w") as bundle:
        for name, text in {**entries, **(changes or {})}.items():
            bundle.writestr(("SeekMemory-Gateway/" if gateway else "") + name, text)
    checksum = archive.with_suffix(".zip.sha256") if gateway else folder / "SHA256SUMS"
    checksum.write_text(f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n")
    return Fixture(program, archive, () if gateway else ("--astrbot-version", "4.30.5"), original, marker.encode())


def switches(repo: Path, folder: Path) -> dict[str, bool] | None:
    script = repo / "scripts/offline_upgrade.py"
    if not script.is_file():
        return None
    results = {}
    for gateway in (False, True):
        label = "gateway" if gateway else "plugin"
        root = folder / label
        fixture = prepare(root, gateway)
        marker = fixture.program / "metadata.yaml"
        target = ("--installed", fixture.program)
        args = (*target, fixture.archive, *fixture.host)
        confirm = "--confirm-stopped"
        rollback = (*target, "--rollback")
        before = set(root.iterdir())
        results[label + "_preview"] = (_run(script, root, 0, "仅预览", *args)
                                       and marker.read_bytes() == fixture.original and before == set(root.iterdir()))
        private = fixture.program / "memory.db"
        private.write_bytes(b"untouched")
        results[label + "_mixed"] = (_run(script, root, 1, "非发布文件", *args, confirm)
                                     and private.read_bytes() == b"untouched" and marker.read_bytes() == fixture.original)
        private.unlink()
        results[label + "_apply"] = (_run(script, root, 0, "升级完成", *args, confirm)
                                     and marker.read_bytes() == fixture.new)
        results[label + "_repeat"] = _run(script, root, 0, "无需升级", *args, confirm)
        results[label + "_preview_restore"] = (_run(script, root, 0, "可恢复", *rollback)
                                               and marker.read_bytes() == fixture.new)
        marker.write_bytes(b"user changes")
        results[label + "_changed"] = (_run(script, root, 1, "当前程序已变化", *rollback, confirm)
                                       and marker.read_bytes() == b"user changes")
        marker.write_bytes(fixture.new)
        results[label + "_restore"] = (_run(script, root, 0, "已恢复原程序", *rollback, confirm)
                                       and marker.read_bytes() == fixture.original)
        results[label + "_repeat_restore"] = _run(script, root, 1, "未找到", *rollback, confirm)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    repo = parser.parse_args().repo.resolve(strict=True)
    if not (repo / "scripts/check_upgrade.py").is_file():
        parser.error("missing preflight CLI")
    for probe in (preflight, switches):
        with TemporaryDirectory() as tmp:
            outcomes = probe(repo, Path(tmp))
        if outcomes is None:
            print(f"{probe.__name__}: unsupported")
        else:
            print(f"{probe.__name__}: {sum(outcomes.values())}/{len(outcomes)}")
            if not all(outcomes.values()):
                raise SystemExit("Failed: " + ", ".join(k for k, ok in outcomes.items() if not ok))


if __name__ == "__main__":
    main()
