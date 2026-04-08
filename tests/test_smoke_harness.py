from pathlib import Path


def test_smoke_harness_script_exists() -> None:
    assert Path("scripts/run_smoke_checks.py").exists()
