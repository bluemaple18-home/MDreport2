#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from infra.sqlite.bootstrap import bootstrap_health, build_config, resolve_manifest_rel

Status = Literal["pass", "warn", "fail"]


@dataclass(frozen=True)
class RuntimeProfile:
    env: str
    manifest: str
    db_path: str
    artifact_root: str
    data_seed_root: str
    forbidden_paths: tuple[str, ...] = ()
    required_paths: tuple[str, ...] = ()


PROFILES: dict[str, RuntimeProfile] = {
    "mini-test": RuntimeProfile(
        env="test",
        manifest="bootstrap.test.manifest.json",
        db_path="data_test/mdrep.test.sqlite",
        artifact_root="artifacts_test",
        data_seed_root="data_seed_test",
        required_paths=("data_sandbox",),
    ),
    "cloud-prod": RuntimeProfile(
        env="prod",
        manifest="bootstrap.manifest.json",
        db_path="data/mdrep.sqlite",
        artifact_root="artifacts",
        data_seed_root="data_seed",
        forbidden_paths=("data_test", "data_sandbox"),
    ),
    "local-prod": RuntimeProfile(
        env="prod",
        manifest="bootstrap.manifest.json",
        db_path="data/mdrep.sqlite",
        artifact_root="artifacts",
        data_seed_root="data_seed",
    ),
}

ENV_DEFAULTS: dict[str, RuntimeProfile] = {
    "prod": PROFILES["local-prod"],
    "test": RuntimeProfile(
        env="test",
        manifest="bootstrap.test.manifest.json",
        db_path="data_test/mdrep.test.sqlite",
        artifact_root="artifacts_test",
        data_seed_root="data_seed_test",
    ),
}


def _resolve_project_root(raw_root: str | None) -> Path:
    if raw_root:
        return Path(raw_root).expanduser().resolve()
    return ROOT_DIR


def _relative_to_root(root: Path, path: Path) -> str | None:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return None


def _check(checks: list[dict[str, str]], status: Status, name: str, detail: str) -> None:
    checks.append({"status": status, "name": name, "detail": detail})


def _expected_profile(profile: str | None, env: str | None) -> RuntimeProfile:
    if profile:
        return PROFILES[profile]
    normalized_env = str(env or "prod").strip().lower()
    if normalized_env not in ENV_DEFAULTS:
        raise ValueError(f"unsupported env: {env}")
    return ENV_DEFAULTS[normalized_env]


def evaluate_runtime_environment(
    *,
    root: Path,
    env: str | None = None,
    manifest: str | None = None,
    profile: str | None = None,
) -> dict[str, object]:
    expected = _expected_profile(profile, env)
    runtime_env = env or expected.env
    manifest_rel = resolve_manifest_rel(manifest or expected.manifest, runtime_env)
    cfg = build_config(root, manifest_rel, runtime_env)
    health = bootstrap_health(root, cfg.manifest_rel, cfg.runtime_env)
    checks: list[dict[str, str]] = []

    _check(
        checks,
        "pass" if cfg.runtime_env == expected.env else "fail",
        "runtime_env",
        f"actual={cfg.runtime_env} expected={expected.env}",
    )
    _check(
        checks,
        "pass" if cfg.manifest_rel == expected.manifest else "fail",
        "manifest",
        f"actual={cfg.manifest_rel} expected={expected.manifest}",
    )

    actual_db_rel = _relative_to_root(root, cfg.db_path)
    _check(
        checks,
        "pass" if actual_db_rel == expected.db_path else "fail",
        "db_path",
        f"actual={actual_db_rel or cfg.db_path} expected={expected.db_path}",
    )
    _check(
        checks,
        "pass" if cfg.db_path.exists() else "fail",
        "db_exists",
        str(cfg.db_path),
    )

    actual_artifact_rel = _relative_to_root(root, cfg.artifact_root)
    _check(
        checks,
        "pass" if actual_artifact_rel == expected.artifact_root else "fail",
        "artifact_root",
        f"actual={actual_artifact_rel or cfg.artifact_root} expected={expected.artifact_root}",
    )

    actual_seed_rel = _relative_to_root(root, cfg.data_seed_root)
    _check(
        checks,
        "pass" if actual_seed_rel == expected.data_seed_root else "fail",
        "data_seed_root",
        f"actual={actual_seed_rel or cfg.data_seed_root} expected={expected.data_seed_root}",
    )

    for rel in expected.required_paths:
        path = root / rel
        _check(checks, "pass" if path.exists() else "warn", f"required_path:{rel}", str(path))

    for rel in expected.forbidden_paths:
        path = root / rel
        _check(checks, "fail" if path.exists() else "pass", f"forbidden_path:{rel}", str(path))

    _check(
        checks,
        "pass" if health.get("status") == "ok" else "fail",
        "bootstrap_health",
        f"status={health.get('status')} reason={health.get('reason_code', '')}",
    )

    status = "fail" if any(item["status"] == "fail" for item in checks) else "ok"
    if status == "ok" and any(item["status"] == "warn" for item in checks):
        status = "warn"

    return {
        "status": status,
        "profile": profile or "",
        "root": str(root),
        "env": cfg.runtime_env,
        "manifest": cfg.manifest_rel,
        "db_path": str(cfg.db_path),
        "artifact_root": str(cfg.artifact_root),
        "checks": checks,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate MDreport runtime environment layout")
    parser.add_argument("--root", default=None)
    parser.add_argument("--env", choices=["prod", "test"], default=None)
    parser.add_argument("--manifest", default=None)
    parser.add_argument("--profile", choices=sorted(PROFILES), default=None)
    parser.add_argument("--json", action="store_true", dest="as_json")
    return parser


def _print_text(report: dict[str, object]) -> None:
    print(f"status={report['status']}")
    print(f"profile={report['profile'] or 'env-default'}")
    print(f"env={report['env']}")
    print(f"manifest={report['manifest']}")
    print(f"db_path={report['db_path']}")
    for item in report["checks"]:
        print(f"{item['status']}\t{item['name']}\t{item['detail']}")


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    root = _resolve_project_root(args.root)
    report = evaluate_runtime_environment(
        root=root,
        env=args.env,
        manifest=args.manifest,
        profile=args.profile,
    )
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_text(report)
    return 0 if report["status"] in {"ok", "warn"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
