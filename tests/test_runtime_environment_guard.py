from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from infra.sqlite.bootstrap import bootstrap_init
from scripts.check_runtime_environment import evaluate_runtime_environment


class RuntimeEnvironmentGuardTests(unittest.TestCase):
    def _make_project(self, root: Path) -> None:
        source = Path(__file__).resolve().parents[1]
        (root / "migrations").mkdir(parents=True, exist_ok=True)
        (root / "templates").mkdir(parents=True, exist_ok=True)
        (root / "migrations" / "0001_initial.sql").write_text(
            (source / "migrations" / "0001_initial.sql").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        (root / "templates" / "template_registry.seed.json").write_text(
            json.dumps(
                [
                    {
                        "template_id": "dsp-default",
                        "template_version": "v1",
                        "workflow": "dsp",
                        "mapping_version": "v1",
                        "is_active": 1,
                        "meta_json": {},
                    }
                ],
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (root / "templates" / "ruleset.seed.json").write_text(
            json.dumps(
                [
                    {
                        "rule_version": "v1",
                        "rule_hash": "h1",
                        "meta_json": {},
                    }
                ],
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (root / "bootstrap.manifest.json").write_text(
            json.dumps(
                {
                    "project_id": "mdrep-prod",
                    "env": "prod",
                    "db": {"path": "data/mdrep.sqlite"},
                    "schema": {"target_version": "0001"},
                    "template_registry": {"seed": "templates/template_registry.seed.json"},
                    "rule_registry": {"seed": "templates/ruleset.seed.json"},
                    "data_seed": {"root": "data_seed", "raw_sources": []},
                    "feature_flags": {"strict_acceptance_gate": True},
                    "artifact_root": "artifacts",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (root / "bootstrap.test.manifest.json").write_text(
            json.dumps(
                {
                    "project_id": "mdrep-test",
                    "env": "test",
                    "db": {"path": "data_test/mdrep.test.sqlite"},
                    "schema": {"target_version": "0001"},
                    "template_registry": {"seed": "templates/template_registry.seed.json"},
                    "rule_registry": {"seed": "templates/ruleset.seed.json"},
                    "data_seed": {"root": "data_seed_test", "raw_sources": []},
                    "feature_flags": {"enable_test_hooks": True, "strict_acceptance_gate": True},
                    "artifact_root": "artifacts_test",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    def test_mini_test_profile_accepts_test_db_and_sandbox(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_project(root)
            bootstrap_init(root, runtime_env="test")
            (root / "data_sandbox" / "matt").mkdir(parents=True)

            report = evaluate_runtime_environment(root=root, profile="mini-test")

            self.assertEqual(report["status"], "ok")
            self.assertEqual(report["env"], "test")
            self.assertTrue(str(report["db_path"]).endswith("data_test/mdrep.test.sqlite"))

    def test_cloud_prod_profile_rejects_test_and_sandbox_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_project(root)
            bootstrap_init(root, runtime_env="prod")
            (root / "data_test").mkdir(parents=True, exist_ok=True)
            (root / "data_sandbox" / "matt").mkdir(parents=True)

            report = evaluate_runtime_environment(root=root, profile="cloud-prod")

            self.assertEqual(report["status"], "fail")
            failed = {item["name"] for item in report["checks"] if item["status"] == "fail"}
            self.assertIn("forbidden_path:data_test", failed)
            self.assertIn("forbidden_path:data_sandbox", failed)

    def test_cloud_prod_profile_accepts_prod_only_layout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_project(root)
            bootstrap_init(root, runtime_env="prod")

            report = evaluate_runtime_environment(root=root, profile="cloud-prod")

            self.assertEqual(report["status"], "ok")
            self.assertEqual(report["env"], "prod")
            self.assertTrue(str(report["db_path"]).endswith("data/mdrep.sqlite"))


if __name__ == "__main__":
    unittest.main()
