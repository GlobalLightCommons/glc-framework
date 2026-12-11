import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import validation_artifacts as artifacts

class RerunArtifactTests(unittest.TestCase):
    def test_newest_attempt_wins_even_with_lower_id(self):
        old = dict(id=200, name="validation-report", created_at="2026-12-11T11:48:05Z", expired=False)
        new = dict(id=100, name="validation-report", created_at="2026-12-11T11:55:33Z", expired=False)
        expired = dict(new, id=300, created_at="2026-12-11T12:00:00Z", expired=True)
        unrelated = dict(new, id=400, name="other", created_at="2026-12-11T12:01:00Z")
        with patch.object(artifacts, "list_runs_for_sha", return_value=[dict(id=1, conclusion="success")]), patch.object(artifacts, "github_get_json", return_value={"artifacts": [old, new, expired, unrelated]}):
            selected = artifacts.find_validation_artifact("owner/repo", "commit", require_success=True)
        self.assertEqual(selected["artifact"], new)
