"""Verification test ensuring T-15 Release Candidate artifact checksums match files on disk."""

from pathlib import Path
from tools.verify_and_lock_rc import verify_rc


def test_rc_manifest_checksums_and_baseline_match():
    root = Path(__file__).resolve().parent.parent
    result = verify_rc(root)
    assert result["passed"] is True, f"RC verification failed: {result['errors']}"
    assert result["checked_count"] >= 15
