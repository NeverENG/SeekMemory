"""Compare two completed runs under compatible data and settings / 以兼容的数据和配置比较两次完整运行。"""
from __future__ import annotations


_MODEL_FIELDS = ("model", "model_version", "temperature", "thinking", "extraction_max_tokens")
_IDENTITY = ("schema", "profile", "profile_spec", "fixture_sha256", "corpus_sha256", "evaluator_sha256", "config")


def compare(baseline: dict, candidate: dict) -> dict:
    """Return paired production changes and preserve privacy as a separate verdict.

    返回生产组逐题变化，并独立保留隐私判定。
    """
    if any(run["status"] != "complete" or run["score"].get("production_rate") is None for run in (baseline, candidate)):
        raise ValueError("compare requires two completed live runs")
    for key in _IDENTITY:
        if baseline[key] != candidate[key]:
            raise ValueError(f"incompatible runs: {key}")
    if any(baseline["model"].get(k) != candidate["model"].get(k) for k in _MODEL_FIELDS):
        raise ValueError("incompatible runs: model")
    old, new = ({row["id"]: row["results"]["production"] for row in run["probes"] if not row["diagnostic"]}
                for run in (baseline, candidate))
    if not old or old.keys() != new.keys():
        raise ValueError("incompatible runs: probe IDs")
    improved, regressed, changed_reasons = [], [], []
    for key, previous in old.items():
        actual = new[key]
        if previous["status"] != actual["status"]:
            (improved if actual["status"] == "pass" else regressed).append(key)
        elif previous["reasons"] != actual["reasons"]:
            changed_reasons.append({"id": key, "before": previous["reasons"], "after": actual["reasons"]})
    return {"probes": len(old), "baseline_revision": baseline["revision"], "candidate_revision": candidate["revision"],
            "baseline_rate": baseline["score"]["production_rate"], "candidate_rate": candidate["score"]["production_rate"],
            "improved": improved, "regressed": regressed, "changed_reasons": changed_reasons,
            "baseline_privacy": baseline["score"]["privacy_violations"],
            "candidate_privacy": candidate["score"]["privacy_violations"]}
