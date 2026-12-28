"""Exercise the publish step offline with fake release assets and a local GitHub stand-in."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
ASSETS = {"astrbot_plugin_seekmemory.zip": "SHA256SUMS",
          "seekmemory-gateway.zip": "seekmemory-gateway.zip.sha256"}
JOBS = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8"))["jobs"]


class ReleasePackageContract(unittest.TestCase):
    def test_verified_pair_is_the_only_publish_input(self):
        build = JOBS["build"]
        upload = next(s for s in build["steps"] if s.get("uses", "").startswith("actions/upload-artifact@"))
        commands = "\n".join(s.get("run", "") for s in build["steps"][:build["steps"].index(upload)])
        for script in ("package_plugin", "package_gateway"):
            self.assertIn(f'python scripts/{script}.py --tag "$RELEASE_TAG"', commands)
        self.assertIn("python scripts/verify_distribution.py --dist dist", commands)
        self.assertEqual(set(upload["with"]["path"].split()), {"dist/" + f for pair in ASSETS.items() for f in pair})
        publish = JOBS["publish"]
        self.assertEqual(publish["needs"], "build")
        self.assertIn("github.event_name == 'push'", publish["if"])
        self.assertIn("github.event.created", publish["if"])
        self.assertIn("refs/tags/v", publish["if"])
        download = next(s for s in publish["steps"] if s.get("uses", "").startswith("actions/download-artifact@"))
        self.assertEqual(download["with"]["artifact-ids"], "${{ needs.build.outputs.artifact_id }}")
        self.assertEqual(build["outputs"]["artifact_id"], "${{ steps." + upload["id"] + ".outputs.artifact-id }}")

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash") and shutil.which("sha256sum"), "Ubuntu publication tools")
    def test_publication_accepts_only_an_intact_pair_on_the_original_tag(self):
        script = JOBS["publish"]["steps"][-1]["run"]
        # A private PATH prevents this test from calling the real GitHub CLI.
        fake = """
gh() {
  if [[ $1 == api ]]; then echo "$TAG_SHA"; return; fi
  [[ $1 == release && $2 == create ]] || return 1
  printf '%s\\n' "$@" > ../published
}
"""
        for case in ("stable", "candidate", "moved-tag", *ASSETS, *ASSETS.values()):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                dist = root / "dist"
                dist.mkdir()
                for tool in ("sha256sum", "cat", "cmp"):
                    (root / tool).symlink_to(shutil.which(tool))
                for archive, sidecar in ASSETS.items():
                    data = archive.encode()
                    (dist / archive).write_bytes(data)
                    (dist / sidecar).write_text(f"{hashlib.sha256(data).hexdigest()}  {archive}\n")
                if case not in ("stable", "candidate", "moved-tag"):
                    (dist / case).write_bytes(b"damaged")
                tag = "v1.2.3" if case == "stable" else "v1.2.3-rc.4"
                result = subprocess.run([shutil.which("bash"), "-eo", "pipefail", "-c", fake + script],
                                        cwd=root, capture_output=True, timeout=10,
                                        env={"PATH": folder, "RELEASE_TAG": tag, "GH_REPO": "local/test",
                                             "GITHUB_SHA": "abc", "TAG_SHA": "def" if case == "moved-tag" else "abc"})
                published = root / "published"
                if case not in ("stable", "candidate"):
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(published.exists())
                    continue
                self.assertEqual(result.returncode, 0, result.stderr)
                args = published.read_text().splitlines()
                self.assertEqual(args[:3], ["release", "create", tag])
                self.assertEqual(set(args[3:7]), set(ASSETS) | set(ASSETS.values()))
                self.assertIn("--verify-tag", args)
                self.assertEqual("--prerelease" in args, case == "candidate")
