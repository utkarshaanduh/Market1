"""Static checks for the GitHub Actions workflow; no workflow is triggered."""

from pathlib import Path

import yaml

WORKFLOW_PATH = Path(__file__).parents[1] / ".github" / "workflows" / "daily-update.yml"


def load_workflow():
    return yaml.load(WORKFLOW_PATH.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)


def test_daily_workflow_uses_github_hosted_runner_and_minimal_permissions():
    workflow = load_workflow()
    assert workflow["permissions"] == {"contents": "write"}
    assert workflow["on"]["workflow_dispatch"] == ""
    assert workflow["on"]["schedule"][0]["cron"] == "30 11 * * *"

    job = workflow["jobs"]["update"]
    assert job["runs-on"] == "ubuntu-latest"
    assert "self-hosted" not in WORKFLOW_PATH.read_text(encoding="utf-8")
    assert job["timeout-minutes"] == "30"


def test_workflow_runs_tests_before_fetch_and_persists_database():
    steps = load_workflow()["jobs"]["update"]["steps"]
    names = [step.get("name") for step in steps]
    actions = {step["uses"] for step in steps if "uses" in step}
    assert names.index("Install dependencies and run tests") < names.index("Fetch permitted automated sources")
    assert names.index("Fetch permitted automated sources") < names.index("Persist database to data branch")
    assert names.index("Persist database to data branch") < names.index("Upload database artifact")
    assert actions == {
        "actions/checkout@v7",
        "actions/setup-python@v7",
        "actions/upload-artifact@v7",
    }
    assert "git push origin \"$commit:refs/heads/data\"" in WORKFLOW_PATH.read_text(encoding="utf-8")


def test_workflow_retains_partial_fetch_success_before_reporting_failure():
    workflow_text = WORKFLOW_PATH.read_text(encoding="utf-8")
    assert 'echo "exit_code=$fetch_status" >> "$GITHUB_OUTPUT"' in workflow_text
    assert "Mark source failures" in workflow_text