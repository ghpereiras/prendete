"""scripts/dora.py: the DORA metrics, computed from data a test builds by hand (no network, no GitHub).

The dates here are fixed on purpose: every function under test is given its clock, and none validates against the
real "now", so they cannot go stale the way a test that creates an event can.
"""

import importlib.util
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("dora", ROOT / "scripts" / "dora.py")
dora = importlib.util.module_from_spec(_spec)
sys.modules["dora"] = dora  # dataclasses look their module up here
_spec.loader.exec_module(dora)

T0 = datetime(2030, 1, 7, 12, 0, tzinfo=timezone.utc)


def at(minutes: float) -> datetime:
    return T0 + timedelta(minutes=minutes)


def iso(minutes: float) -> str:
    return at(minutes).isoformat().replace("+00:00", "Z")


def step(name: str, conclusion: str) -> dict:
    return {"name": name, "conclusion": conclusion}


def deploy_job(backend="skipped", frontend="skipped", finished=10) -> list[dict]:
    return [
        {
            "name": "Deploy to Render",
            "completed_at": iso(finished),
            "steps": [
                step("Decide what to deploy", "success"),
                step("Deploy the backend", backend),
                step("Deploy the frontend", frontend),
                step("Nothing to deploy", "success" if backend == frontend == "skipped" else "skipped"),
            ],
        }
    ]


def run(sha="a" * 40, event="workflow_run", run_id=1) -> dict:
    return {"id": run_id, "head_sha": sha, "event": event, "updated_at": iso(11)}


def deployment(sha, minutes, services=("backend",), failed=(), trigger="workflow_run", run_id=1):
    return dora.Deployment(
        run_id=run_id,
        sha=sha,
        finished_at=at(minutes),
        trigger=trigger,
        services=frozenset(services),
        failed_services=frozenset(failed),
    )


def pr(number, merge_sha, merged, first_commit, files=("app/main.py",), author="ana", title="A change"):
    return dora.PullRequest(
        number=number,
        title=title,
        author=author,
        merged_at=at(merged),
        merge_sha=merge_sha,
        first_commit_at=at(first_commit),
        files=tuple(files),
    )


# --- reading the deploy runs -------------------------------------------------------------------------------------


def test_a_run_that_deployed_the_backend_is_a_deployment():
    d = dora.parse_deploy_run(run(), deploy_job(backend="success"))

    assert d.services == {"backend"}
    assert d.failed_services == frozenset()
    assert d.finished_at == at(10)  # the job's end, not the run's
    assert d.trigger == "workflow_run"


def test_a_run_can_deploy_both_services():
    d = dora.parse_deploy_run(run(), deploy_job(backend="success", frontend="success"))

    assert d.services == {"backend", "frontend"}


def test_a_failed_deploy_step_is_a_failed_service():
    d = dora.parse_deploy_run(run(), deploy_job(backend="failure", frontend="skipped"))

    assert d.services == frozenset()
    assert d.failed_services == {"backend"}


def test_a_run_with_nothing_to_deploy_is_not_a_deployment():
    assert dora.parse_deploy_run(run(), deploy_job()) is None
    assert dora.parse_deploy_run(run(), []) is None


# --- which services a change reaches -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "files, expected",
    [
        (["app/routers/events.py"], {"backend"}),
        (["alembic/versions/x.py", "requirements.txt"], {"backend"}),
        (["frontend/src/App.tsx"], {"frontend"}),
        ([".node-version"], {"frontend"}),
        (["app/main.py", "frontend/package.json"], {"backend", "frontend"}),
        (["README.md", "DEPLOY.md", ".github/workflows/ci.yml", "tests/test_x.py", "docs/a.md"], set()),
        # A name that merely starts like a path is not inside it.
        (["application/x.py", "frontend-notes.md", "alembic.ini.bak"], set()),
    ],
)
def test_sides_of(files, expected):
    assert dora.sides_of(files) == expected


def test_the_path_lists_are_the_ones_the_deploy_workflow_uses():
    # If they drift apart the lead time would count (or miss) pull requests the deploy treats differently.
    workflow = (ROOT / ".github" / "workflows" / "deploy.yml").read_text()

    def listed(name):
        return tuple(re.search(rf"^\s*{name}: (.+)$", workflow, re.M).group(1).split())

    assert dora.BACKEND_PATHS == listed("BACKEND_PATHS")
    assert dora.FRONTEND_PATHS == listed("FRONTEND_PATHS")


# --- lead time ----------------------------------------------------------------------------------------------------


COMMIT_TIMES = {"first": at(0), "m1": at(30), "m2": at(60), "m3": at(90)}


def test_lead_time_runs_from_the_first_commit_to_the_deployment_that_contains_the_change():
    prs = [pr(1, "m1", merged=30, first_commit=5)]
    deployments = [deployment("first", 20), deployment("m1", 40), deployment("m2", 70)]

    [row] = dora.lead_times(prs, deployments, COMMIT_TIMES)

    assert row["deployed_at"] == at(40)  # the deploy of an older commit (20) does not contain it
    assert row["lead_time_s"] == 35 * 60


def test_a_later_deployment_contains_an_earlier_merge():
    prs = [pr(1, "m1", merged=30, first_commit=5)]
    # Its own commit never deployed (a red CI, say); the next green one carries it.
    deployments = [deployment("first", 20), deployment("m2", 70)]

    [row] = dora.lead_times(prs, deployments, COMMIT_TIMES)

    assert row["deployed_at"] == at(70)


def test_a_pull_request_that_touches_both_services_waits_for_the_slower_one():
    prs = [pr(1, "m1", merged=30, first_commit=5, files=["app/a.py", "frontend/b.ts"])]
    deployments = [
        deployment("first", 20),
        deployment("m1", 40, services=("backend",)),
        deployment("m2", 80, services=("frontend",)),
    ]

    [row] = dora.lead_times(prs, deployments, COMMIT_TIMES)

    assert row["sides"] == ["backend", "frontend"]
    assert row["deployed_at"] == at(80)


def test_a_pull_request_not_deployed_yet_has_no_lead_time():
    prs = [pr(1, "m2", merged=60, first_commit=50)]

    [row] = dora.lead_times(prs, [deployment("first", 20)], COMMIT_TIMES)

    assert row["deployed_at"] is None
    assert row["lead_time_s"] is None


def test_documentation_only_pull_requests_have_no_lead_time():
    prs = [pr(1, "m1", merged=30, first_commit=5, files=["README.md", ".github/workflows/ci.yml"])]

    assert dora.lead_times(prs, [deployment("first", 20), deployment("m2", 70)], COMMIT_TIMES) == []


def test_changes_merged_before_the_first_recorded_deploy_are_left_out():
    # Render deployed those by itself and nothing was written down: their "lead time" would be an artifact.
    prs = [pr(1, "first", merged=0, first_commit=-5)]

    assert dora.lead_times(prs, [deployment("m1", 40)], COMMIT_TIMES) == []


def test_lead_time_summary_reports_the_median_with_and_without_bots():
    rows = [
        {"author": "ana", "lead_time_s": 600},
        {"author": "bob", "lead_time_s": 1800},
        {"author": "dependabot[bot]", "lead_time_s": 86400},
        {"author": "ana", "lead_time_s": None},
    ]

    summary = dora.lead_time_summary(rows)

    assert summary["count"] == 3
    assert summary["pending"] == 1
    assert summary["median_s"] == 1800
    assert summary["median_without_bots_s"] == 1200


# --- stability ---------------------------------------------------------------------------------------------------


def test_change_failure_rate_counts_failed_deploys_and_reverts():
    deployments = [deployment("a", 1), deployment("b", 2), deployment("c", 3, services=(), failed=("backend",))]
    prs = [pr(7, "x", 5, 4, title='Revert "A change"'), pr(8, "y", 6, 5)]

    cfr = dora.change_failure_rate(deployments, prs)

    assert cfr["deployments"] == 3
    assert cfr["failed_deploys"] == 1
    assert [r["number"] for r in cfr["reverts"]] == [7]
    assert cfr["rate"] == pytest.approx(2 / 3)


def test_change_failure_rate_is_unknown_without_deployments():
    assert dora.change_failure_rate([], [])["rate"] is None


def test_recovery_time_is_until_a_later_deploy_of_the_same_service_succeeds():
    deployments = [
        deployment("a", 10, services=(), failed=("backend",)),
        deployment("b", 15, services=("frontend",)),  # another service: not a recovery
        deployment("c", 40, services=("backend",)),
    ]

    rec = dora.recovery_times(deployments)

    assert rec["failures"] == 1
    assert rec["open"] == 0
    assert rec["events"][0]["recovery_s"] == 30 * 60
    assert rec["median_s"] == 30 * 60


def test_a_failure_with_no_later_success_stays_open():
    rec = dora.recovery_times([deployment("a", 10, services=(), failed=("backend",))])

    assert rec["open"] == 1
    assert rec["median_s"] is None


# --- frequency and CI ----------------------------------------------------------------------------------------------


def test_deployment_frequency_counts_deployments_and_the_days_they_happened():
    deployments = [
        deployment("a", 0),
        deployment("b", 60),
        deployment("c", 60 * 24 * 2, services=("backend", "frontend"), trigger="workflow_dispatch"),
        deployment("d", 5, services=(), failed=("backend",)),  # failed: not a deployment
    ]

    freq = dora.deployment_frequency(deployments, days=14)

    assert freq["count"] == 3
    assert freq["per_week"] == 1.5
    assert freq["days_with_deploys"] == 2
    assert freq["by_service"] == {"backend": 3, "frontend": 1}
    assert freq["by_trigger"] == {"workflow_dispatch": 1, "workflow_run": 2}


def test_ci_durations_use_passing_runs_inside_the_window():
    def ci(event, start, end, conclusion="success", created=None):
        return {
            "event": event,
            "conclusion": conclusion,
            "created_at": iso(created if created is not None else start),
            "run_started_at": iso(start),
            "updated_at": iso(end),
        }

    runs = [
        ci("pull_request", 0, 3),
        ci("pull_request", 10, 15),
        ci("pull_request", 20, 21, conclusion="failure"),
        ci("push", 30, 33),
        ci("pull_request", -9999, -9990),  # before the window
    ]

    result = dora.ci_durations(runs, since=at(-60))

    assert result["pull_request"]["count"] == 2
    assert result["pull_request"]["median_s"] == 4 * 60
    assert result["push"]["median_s"] == 3 * 60


# --- numbers and output --------------------------------------------------------------------------------------------


def test_percentile_and_median():
    assert dora.percentile([], 90) is None
    assert dora.percentile([5], 90) == 5
    assert dora.percentile(list(range(1, 11)), 90) == 9  # nearest rank
    assert dora.median([1, 2, 10]) == 2
    assert dora.median([]) is None


@pytest.mark.parametrize(
    "seconds, text",
    [(None, "n/a"), (42, "42 s"), (188, "3 min 08 s"), (3900, "1 h 05 min"), (3 * 86400 + 5 * 3600, "3 d 5 h")],
)
def test_fmt_duration(seconds, text):
    assert dora.fmt_duration(seconds) == text


def _report(deployments, prs, commit_times):
    return dora.build_report(
        repo="o/r",
        days=30,
        now=at(120),
        deployments=deployments,
        prs=prs,
        commit_times=commit_times,
        ci_runs=[],
    )


def test_the_report_renders_and_serializes_with_data():
    report = _report(
        [deployment("first", 20), deployment("m1", 40)],
        [pr(1, "m1", merged=30, first_commit=5, title="Add the thing")],
        COMMIT_TIMES,
    )

    text = dora.render_markdown(report)
    data = json.loads(json.dumps(dora.to_jsonable(report)))

    assert "Deployment frequency" in text and "Lead time for changes" in text
    assert "#1 Add the thing" in text
    assert data["lead_time"]["rows"][0]["lead_time_s"] == 35 * 60
    assert data["deployments"][0]["services"] == ["backend"]


def test_the_report_renders_when_there_is_nothing_yet():
    text = dora.render_markdown(_report([], [], {}))

    assert "No deployment in this period." in text
    assert "n/a" in text
    json.dumps(dora.to_jsonable(_report([], [], {})))


# --- the page ------------------------------------------------------------------------------------------------------


def _page(deployments=None, prs=None, commit_times=None):
    if deployments is None:
        deployments = [deployment("first", 20, run_id=7), deployment("m1", 40, services=("backend", "frontend"))]
    if prs is None:
        prs = [pr(1, "m1", merged=30, first_commit=5, files=["app/a.py"], title="Add the thing")]
    return dora.render_html(_report(deployments, prs, COMMIT_TIMES if commit_times is None else commit_times))


def test_the_page_shows_the_four_metrics_and_links_to_the_evidence():
    page = _page()

    for label in ("Deployment frequency", "Lead time for changes", "Change failure rate", "Failed deployment recovery"):
        assert label in page
    assert "https://github.com/o/r/pull/1" in page  # the pull request
    assert "https://github.com/o/r/commit/first" in page  # a deployed commit
    assert "https://github.com/o/r/actions/runs/7" in page  # the run that deployed it
    assert "Latest deployments" in page


def test_the_page_escapes_what_comes_from_pull_requests():
    page = _page(prs=[pr(1, "m1", merged=30, first_commit=5, title='<script>alert("x")</script>', author="<b>x</b>")])

    assert "<script" not in page
    assert "&lt;script&gt;" in page
    assert "<b>x</b>" not in page


def test_the_page_is_self_contained():
    # No script, nothing fetched from another site, and every link goes to GitHub, the app or an anchor.
    page = _page()

    assert "<script" not in page.lower()
    assert "<link" not in page.lower() and "src=" not in page.lower() and "@import" not in page
    for href in re.findall(r'href="([^"]*)"', page):
        assert href.startswith(("https://github.com/o/r", "https://prendete.ar")), href


def test_the_page_renders_before_there_is_anything_to_show():
    page = _page(deployments=[], prs=[], commit_times={})

    assert "No deployment recorded yet." in page
    assert "No pull request that reaches production" in page
    assert "Latest deployments" not in page


def test_the_bars_stay_inside_their_track():
    page = _page()

    widths = [float(w) for w in re.findall(r'class="fill" style="width:([0-9.]+)%"', page)]
    # The lead time bar is the longest one; the CI bars have no runs in this report, so they are empty.
    assert max(widths) == 100
    assert all(0 <= w <= 100 for w in widths)


def test_daily_counts_run_from_the_first_deployment_to_today_and_cover_at_least_two_weeks():
    now = at(60 * 24 * 10 + 30)  # ten days after T0
    deployments = [deployment("a", 5), deployment("b", 60 * 24 * 10, services=("frontend",))]

    days = dora.daily_counts(deployments, now)

    assert len(days) == 14
    assert days[-1][0] == now.date()
    assert (days[-1][1], days[-1][2]) == (0, 1)
    assert dora.daily_counts([], now) == []
