from pathlib import Path


def test_targeted_test_runner_script_exists() -> None:
    script = Path("scripts/run_targeted_tests.py")
    assert script.exists()
