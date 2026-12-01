#!/usr/bin/env python3
"""DORA metrics for this repository, computed from what GitHub already knows about it.

    python scripts/dora.py --days 30 --markdown dora.md --json dora.json

Needs only the standard library and a token that can read the repository (GITHUB_TOKEN, GH_TOKEN, or the one the
`gh` CLI holds). The `DORA` workflow runs it and writes the result to the run's summary; the definitions it uses,
and what it cannot see, are in DEPLOY.md ("DORA metrics").

What counts as a deployment is a run of `.github/workflows/deploy.yml` in which a deploy step ran. The history
therefore starts with the first of those runs: before the workflow Render deployed by itself and left no record.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import os
import statistics
import subprocess
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator

API = "https://api.github.com"

# What each service runs from. The same lists as BACKEND_PATHS and FRONTEND_PATHS in deploy.yml (a test keeps them
# equal): a pull request that changes none of these never reaches production, so it has no lead time.
BACKEND_PATHS = ("app", "alembic", "alembic.ini", "requirements.txt")
FRONTEND_PATHS = ("frontend", ".node-version")
SERVICES = {"backend": BACKEND_PATHS, "frontend": FRONTEND_PATHS}

# The names the deploy workflow gives its job and steps.
DEPLOY_JOB = "Deploy to Render"
DEPLOY_STEPS = {"Deploy the backend": "backend", "Deploy the frontend": "frontend"}


# ---------------------------------------------------------------------------------------------------------------
# Data


@dataclass(frozen=True)
class Deployment:
    """One run of the deploy workflow in which at least one service was deployed (or tried to be)."""

    run_id: int
    sha: str  # the commit that was deployed
    finished_at: datetime
    trigger: str  # "workflow_run" after a green CI, "workflow_dispatch" by hand
    services: frozenset[str]  # deployed and confirmed by the workflow
    failed_services: frozenset[str]  # the deploy step failed (or the service never reported the commit)


@dataclass(frozen=True)
class PullRequest:
    number: int
    title: str
    author: str
    merged_at: datetime
    merge_sha: str
    first_commit_at: datetime
    files: tuple[str, ...]


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def sides_of(files: tuple[str, ...] | list[str]) -> set[str]:
    """The services a set of changed files can reach production through."""
    return {
        service
        for service, paths in SERVICES.items()
        if any(f == p or f.startswith(p + "/") for f in files for p in paths)
    }


def is_bot(author: str) -> bool:
    return author.endswith("[bot]")


def is_revert(pr: PullRequest) -> bool:
    return pr.title.startswith("Revert ")


# ---------------------------------------------------------------------------------------------------------------
# Reading the deploy runs


def parse_deploy_run(run: dict[str, Any], jobs: list[dict[str, Any]]) -> Deployment | None:
    """A Deployment from a run of the deploy workflow and its jobs, or None if no deploy step ran in it (the
    run found nothing to deploy, or the CI was red)."""
    job = next((j for j in jobs if j.get("name") == DEPLOY_JOB), None)
    if job is None:
        return None
    done: set[str] = set()
    failed: set[str] = set()
    for step in job.get("steps", []):
        service = DEPLOY_STEPS.get(step.get("name"))
        if service is None:
            continue
        if step.get("conclusion") == "success":
            done.add(service)
        elif step.get("conclusion") == "failure":
            failed.add(service)
    if not done and not failed:
        return None
    finished = job.get("completed_at") or run.get("updated_at")
    return Deployment(
        run_id=run["id"],
        sha=run["head_sha"],
        finished_at=parse_time(finished),
        trigger=run["event"],
        services=frozenset(done),
        failed_services=frozenset(failed),
    )


# ---------------------------------------------------------------------------------------------------------------
# The metrics


def percentile(values: list[float], pct: float) -> float | None:
    """Nearest-rank percentile; None for no values."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


def median(values: list[float]) -> float | None:
    return statistics.median(values) if values else None


def deployment_frequency(deployments: list[Deployment], days: int) -> dict[str, Any]:
    made = [d for d in deployments if d.services]
    return {
        "count": len(made),
        "per_week": round(len(made) / days * 7, 2) if days else None,
        "days_with_deploys": len({d.finished_at.date() for d in made}),
        "by_service": {s: sum(1 for d in made if s in d.services) for s in SERVICES},
        "by_trigger": {t: sum(1 for d in made if d.trigger == t) for t in sorted({d.trigger for d in made})},
        "first_tracked": min((d.finished_at for d in made), default=None),
    }


def lead_times(
    prs: list[PullRequest], deployments: list[Deployment], commit_times: dict[str, datetime]
) -> list[dict[str, Any]]:
    """For each merged pull request that can reach production: from its first commit until every service it
    touches has a deployment of a commit that contains it. `commit_times` holds the date of each deployed commit
    and each merge commit; a deployment contains a pull request when its commit is not older than the merge."""
    tracked_from = min(
        (commit_times[d.sha] for d in deployments if d.services and d.sha in commit_times), default=None
    )
    rows = []
    for pr in sorted(prs, key=lambda p: p.merged_at):
        sides = sides_of(pr.files)
        merge_time = commit_times.get(pr.merge_sha)
        # Before the first tracked deploy Render deployed on its own and nothing was recorded.
        if not sides or merge_time is None or tracked_from is None or merge_time < tracked_from:
            continue
        deployed_at = []
        for side in sides:
            candidates = [
                d.finished_at
                for d in deployments
                if side in d.services and d.sha in commit_times and commit_times[d.sha] >= merge_time
            ]
            deployed_at.append(min(candidates) if candidates else None)
        done = None if any(t is None for t in deployed_at) else max(deployed_at)
        rows.append(
            {
                "number": pr.number,
                "title": pr.title,
                "author": pr.author,
                "sides": sorted(sides),
                "first_commit_at": pr.first_commit_at,
                "merged_at": pr.merged_at,
                "deployed_at": done,
                "lead_time_s": (done - pr.first_commit_at).total_seconds() if done else None,
            }
        )
    return rows


def lead_time_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    deployed = [r for r in rows if r["lead_time_s"] is not None]
    humans = [r["lead_time_s"] for r in deployed if not is_bot(r["author"])]
    return {
        "count": len(deployed),
        "pending": len(rows) - len(deployed),
        "median_s": median([r["lead_time_s"] for r in deployed]),
        "p90_s": percentile([r["lead_time_s"] for r in deployed], 90),
        "median_without_bots_s": median(humans),
        "rows": rows,
    }


def change_failure_rate(deployments: list[Deployment], prs: list[PullRequest]) -> dict[str, Any]:
    """Deployments that went wrong over all that were tried. What it can see: a deploy that failed (or that
    the service never confirmed) and a pull request that reverts a commit. A rollback done in Render's page
    leaves no trace in GitHub, so it is not counted."""
    made = [d for d in deployments if d.services]
    failed = [d for d in deployments if d.failed_services]
    reverts = [pr for pr in prs if is_revert(pr)]
    tried = len(made) + len(failed)
    return {
        "deployments": tried,
        "failed_deploys": len(failed),
        "reverts": [{"number": pr.number, "title": pr.title} for pr in reverts],
        "rate": (len(failed) + len(reverts)) / tried if tried else None,
    }


def recovery_times(deployments: list[Deployment]) -> dict[str, Any]:
    """For each failed deploy, the time until a later deployment succeeded for the same service(s)."""
    ordered = sorted(deployments, key=lambda d: d.finished_at)
    events = []
    for failed in (d for d in ordered if d.failed_services):
        fix = next(
            (
                d
                for d in ordered
                if d.finished_at > failed.finished_at and failed.failed_services <= d.services
            ),
            None,
        )
        events.append(
            {
                "sha": failed.sha,
                "services": sorted(failed.failed_services),
                "failed_at": failed.finished_at,
                "recovered_at": fix.finished_at if fix else None,
                "recovery_s": (fix.finished_at - failed.finished_at).total_seconds() if fix else None,
            }
        )
    recovered = [e["recovery_s"] for e in events if e["recovery_s"] is not None]
    return {
        "failures": len(events),
        "open": len(events) - len(recovered),
        "median_s": median(recovered),
        "events": events,
    }


def ci_durations(runs: list[dict[str, Any]], since: datetime) -> dict[str, Any]:
    """How long the CI takes on a pull request and on `main`, from the runs that passed."""
    by_event: dict[str, list[float]] = {"pull_request": [], "push": []}
    for run in runs:
        if run.get("conclusion") != "success" or run.get("event") not in by_event:
            continue
        if parse_time(run["created_at"]) < since:
            continue
        started = parse_time(run.get("run_started_at") or run["created_at"])
        by_event[run["event"]].append((parse_time(run["updated_at"]) - started).total_seconds())
    return {
        event: {"count": len(v), "median_s": median(v), "p90_s": percentile(v, 90)}
        for event, v in by_event.items()
    }


def build_report(
    *,
    repo: str,
    days: int,
    now: datetime,
    deployments: list[Deployment],
    prs: list[PullRequest],
    commit_times: dict[str, datetime],
    ci_runs: list[dict[str, Any]],
) -> dict[str, Any]:
    since = now - timedelta(days=days)
    deployments = [d for d in deployments if d.finished_at >= since]
    prs = [pr for pr in prs if pr.merged_at >= since]
    return {
        "repo": repo,
        "generated_at": now,
        "window_days": days,
        "deployment_frequency": deployment_frequency(deployments, days),
        "lead_time": lead_time_summary(lead_times(prs, deployments, commit_times)),
        "change_failure_rate": change_failure_rate(deployments, prs),
        "recovery_time": recovery_times(deployments),
        "ci": ci_durations(ci_runs, since),
        "deployments": sorted(deployments, key=lambda d: d.finished_at),
    }


# ---------------------------------------------------------------------------------------------------------------
# Output


def fmt_duration(seconds: float | None) -> str:
    if seconds is None:
        return "n/a"
    seconds = int(round(seconds))
    if seconds < 60:
        return f"{seconds} s"
    minutes, sec = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} min {sec:02d} s"
    hours, minutes = divmod(minutes, 60)
    if hours < 48:
        return f"{hours} h {minutes:02d} min"
    days, hours = divmod(hours, 24)
    return f"{days} d {hours} h"


def fmt_time(value: datetime | None) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC") if value else "—"


def fmt_pct(rate: float | None) -> str:
    return "n/a" if rate is None else f"{rate * 100:.0f}%"


def render_markdown(report: dict[str, Any]) -> str:
    freq = report["deployment_frequency"]
    lead = report["lead_time"]
    cfr = report["change_failure_rate"]
    rec = report["recovery_time"]
    ci = report["ci"]
    out = [
        f"## DORA metrics: {report['repo']}",
        "",
        f"Last {report['window_days']} days, up to {fmt_time(report['generated_at'])}. "
        f"First recorded deployment in this period: {fmt_time(freq['first_tracked'])}. Before the deploy workflow "
        f"existed Render deployed by itself and left no record, so nothing earlier can be measured.",
        "",
        "| Metric | Value | How it is measured |",
        "| --- | --- | --- |",
        f"| Deployment frequency | **{freq['count']}** deployments, {freq['per_week']} per week, "
        f"on {freq['days_with_deploys']} days | Runs of the deploy workflow in which a service was deployed "
        f"(backend {freq['by_service']['backend']}, frontend {freq['by_service']['frontend']}) |",
        f"| Lead time for changes | **{fmt_duration(lead['median_s'])}** median, "
        f"{fmt_duration(lead['p90_s'])} p90 ({lead['count']} pull requests) | First commit of a pull request until "
        f"every service it touches runs it. Without bots: {fmt_duration(lead['median_without_bots_s'])} |",
        f"| Change failure rate | **{fmt_pct(cfr['rate'])}** ({cfr['failed_deploys']} failed deploys, "
        f"{len(cfr['reverts'])} reverts, out of {cfr['deployments']}) | Failed deploys and revert pull requests. "
        f"A rollback in Render is not seen |",
        f"| Failed deployment recovery time | **{fmt_duration(rec['median_s'])}** median "
        f"({rec['failures']} failures, {rec['open']} still open) | From a failed deploy until a later one "
        f"succeeds for the same service |",
        "",
        "### Context",
        "",
        "| CI duration | Runs | Median | p90 |",
        "| --- | --- | --- | --- |",
    ]
    for event, label in (("pull_request", "Pull request"), ("push", "Push to `main`")):
        e = ci[event]
        out.append(f"| {label} | {e['count']} | {fmt_duration(e['median_s'])} | {fmt_duration(e['p90_s'])} |")

    out += ["", "### Deployments", ""]
    if report["deployments"]:
        out += ["| Finished | Commit | Trigger | Deployed | Failed |", "| --- | --- | --- | --- | --- |"]
        for d in reversed(report["deployments"]):
            out.append(
                f"| {fmt_time(d.finished_at)} | `{d.sha[:7]}` | {d.trigger} | "
                f"{', '.join(sorted(d.services)) or '—'} | {', '.join(sorted(d.failed_services)) or '—'} |"
            )
    else:
        out.append("No deployment in this period.")

    out += ["", "### Lead time by pull request", ""]
    if lead["rows"]:
        out += [
            "| PR | Touches | Author | First commit | Deployed | Lead time |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for r in reversed(lead["rows"]):
            title = r["title"] if len(r["title"]) <= 60 else r["title"][:57] + "..."
            out.append(
                f"| #{r['number']} {title} | {', '.join(r['sides'])} | {r['author']} | "
                f"{fmt_time(r['first_commit_at'])} | {fmt_time(r['deployed_at'])} | "
                f"{fmt_duration(r['lead_time_s']) if r['lead_time_s'] is not None else 'not deployed yet'} |"
            )
    else:
        out.append("No pull request that reaches production was merged in this period.")

    if rec["events"]:
        out += ["", "### Failed deployments", "", "| Failed | Commit | Services | Recovered | Time |", "| --- | --- | --- | --- | --- |"]
        for e in rec["events"]:
            out.append(
                f"| {fmt_time(e['failed_at'])} | `{e['sha'][:7]}` | {', '.join(e['services'])} | "
                f"{fmt_time(e['recovered_at'])} | {fmt_duration(e['recovery_s'])} |"
            )

    out += [
        "",
        "With this few deployments the numbers show that the process is measured, not a trend: read them as a "
        "record, not as a benchmark. Definitions and limits: DEPLOY.md, \"DORA metrics\".",
        "",
    ]
    return "\n".join(out)


# ---------------------------------------------------------------------------------------------------------------
# The page (GitHub Pages): one self-contained HTML file, no script and nothing loaded from elsewhere

PAGE_CSS = """
:root{--bg:#fbfaf7;--fg:#1d2430;--muted:#5d6675;--card:#fff;--line:#e3e0d8;--accent:#2f6f5e;--b:#2f6f5e;--f:#c27a2c;--bar:#dfe9e5}
@media (prefers-color-scheme:dark){:root{--bg:#14181f;--fg:#e8eaee;--muted:#9aa3b2;--card:#1c222c;--line:#2d3542;--accent:#6fc2a8;--b:#6fc2a8;--f:#e0a15a;--bar:#27382f}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:880px;margin:0 auto;padding:32px 16px 64px}
h1{font-size:1.7rem;margin:0 0 4px}h2{font-size:1.15rem;margin:36px 0 12px}
.sub{color:var(--muted);margin:0 0 4px}
a{color:var(--accent)}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin-top:24px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.card h3{margin:0;font-size:.85rem;font-weight:600;color:var(--muted)}
.big{font-size:1.9rem;font-weight:700;line-height:1.2;margin:6px 0 2px}
.card p{margin:0;color:var(--muted);font-size:.85rem}
.panel{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px}
.days{display:flex;align-items:flex-end;gap:3px;height:120px}
.day{flex:1;min-width:0;height:100%;display:flex;flex-direction:column;justify-content:flex-end}
.seg-b{background:var(--b)}.seg-f{background:var(--f)}
.axis{display:flex;justify-content:space-between;color:var(--muted);font-size:.78rem;margin-top:6px}
.legend{color:var(--muted);font-size:.82rem;margin-top:8px}
.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 4px 0 10px;vertical-align:baseline}
.row{display:grid;grid-template-columns:minmax(90px,30%) 1fr auto;gap:10px;align-items:center;margin:6px 0;font-size:.9rem}
.track{background:var(--bar);border-radius:4px;height:14px}.fill{background:var(--accent);height:14px;border-radius:4px;min-width:3px}
.val{font-variant-numeric:tabular-nums;color:var(--muted)}
table{width:100%;border-collapse:collapse;font-size:.88rem}
th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--muted);font-weight:600}
code{font:.85em ui-monospace,SFMono-Regular,Menlo,monospace}
.scroll{overflow-x:auto}
ul.notes{padding-left:20px;margin:8px 0}ul.notes li{margin:6px 0}
footer{margin-top:40px;color:var(--muted);font-size:.85rem}
"""


def _e(value: Any) -> str:
    return html.escape(str(value), quote=True)


def daily_counts(deployments: list[Deployment], now: datetime, min_days: int = 14) -> list[tuple[Any, int, int]]:
    """(day, backend deployments, frontend deployments) for each day from the first deployment (or the last
    `min_days`, if that is longer ago) up to today."""
    made = [d for d in deployments if d.services]
    if not made:
        return []
    last = now.astimezone(timezone.utc).date()
    start = min(min(d.finished_at.astimezone(timezone.utc).date() for d in made), last - timedelta(days=min_days - 1))
    days, day = [], start
    while day <= last:
        on_day = [d for d in made if d.finished_at.astimezone(timezone.utc).date() == day]
        days.append((day, sum("backend" in d.services for d in on_day), sum("frontend" in d.services for d in on_day)))
        day += timedelta(days=1)
    return days


def _card(label: str, big: str, small: str) -> str:
    return f'<div class="card"><h3>{_e(label)}</h3><div class="big">{_e(big)}</div><p>{_e(small)}</p></div>'


def _bar_row(label_html: str, value: float | None, top: float, text: str) -> str:
    width = 0 if not value or not top else max(1.0, min(100.0, value / top * 100))
    return (
        f'<div class="row"><div>{label_html}</div>'
        f'<div class="track" aria-hidden="true"><div class="fill" style="width:{width:.1f}%"></div></div>'
        f'<div class="val">{_e(text)}</div></div>'
    )


def render_html(report: dict[str, Any]) -> str:
    repo = report["repo"]
    base = f"https://github.com/{repo}"
    freq, lead, cfr = report["deployment_frequency"], report["lead_time"], report["change_failure_rate"]
    rec, ci = report["recovery_time"], report["ci"]
    days = report["window_days"]

    cards = "".join(
        [
            _card(
                "Deployment frequency",
                f"{freq['per_week']} / week" if freq["count"] else "n/a",
                f"{freq['count']} deployments in {days} days (backend {freq['by_service']['backend']}, "
                f"frontend {freq['by_service']['frontend']})",
            ),
            _card(
                "Lead time for changes",
                fmt_duration(lead["median_s"]),
                f"median of {lead['count']} pull requests; p90 {fmt_duration(lead['p90_s'])}; "
                f"without bots {fmt_duration(lead['median_without_bots_s'])}",
            ),
            _card(
                "Change failure rate",
                fmt_pct(cfr["rate"]),
                f"{cfr['failed_deploys']} failed deploys and {len(cfr['reverts'])} reverts out of {cfr['deployments']}",
            ),
            _card(
                "Failed deployment recovery",
                fmt_duration(rec["median_s"]),
                f"median; {rec['failures']} failures, {rec['open']} still open",
            ),
        ]
    )

    counts = daily_counts(report["deployments"], report["generated_at"])
    if counts:
        top = max(b + f for _, b, f in counts) or 1
        columns = "".join(
            f'<div class="day" title="{_e(day.isoformat())}: backend {b}, frontend {f}">'
            f'<div class="seg-f" style="height:{f / top * 100:.1f}%"></div>'
            f'<div class="seg-b" style="height:{b / top * 100:.1f}%"></div></div>'
            for day, b, f in counts
        )
        chart = (
            f'<div class="panel"><div class="days" aria-hidden="true">{columns}</div>'
            f'<div class="axis"><span>{_e(counts[0][0].isoformat())}</span><span>{_e(counts[-1][0].isoformat())}</span></div>'
            f'<div class="legend"><span class="sw" style="background:var(--b)"></span>backend'
            f'<span class="sw" style="background:var(--f)"></span>frontend '
            f"(one deployment can count for both). Day by day, UTC.</div></div>"
        )
    else:
        chart = '<div class="panel">No deployment recorded yet.</div>'

    lead_rows = list(reversed(lead["rows"]))
    lead_top = max((r["lead_time_s"] or 0 for r in lead_rows), default=0)
    lead_bars = "".join(
        _bar_row(
            f'<a href="{_e(base)}/pull/{int(r["number"])}">#{int(r["number"])}</a> {_e(", ".join(r["sides"]))}',
            r["lead_time_s"],
            lead_top,
            fmt_duration(r["lead_time_s"]) if r["lead_time_s"] is not None else "not deployed yet",
        )
        for r in lead_rows
    )
    lead_panel = (
        f'<div class="panel">{lead_bars}</div>'
        if lead_rows
        else '<div class="panel">No pull request that reaches production was merged in this period.</div>'
    )
    lead_table = ""
    if lead_rows:
        lead_table = (
            '<div class="scroll"><table><thead><tr><th>Pull request</th><th>Author</th><th>First commit</th>'
            "<th>In production</th></tr></thead><tbody>"
            + "".join(
                f'<tr><td><a href="{_e(base)}/pull/{int(r["number"])}">#{int(r["number"])}</a> {_e(r["title"])}</td>'
                f"<td>{_e(r['author'])}</td><td>{_e(fmt_time(r['first_commit_at']))}</td>"
                f"<td>{_e(fmt_time(r['deployed_at']))}</td></tr>"
                for r in lead_rows
            )
            + "</tbody></table></div>"
        )

    ci_top = max((ci[e]["median_s"] or 0 for e in ci), default=0)
    ci_bars = "".join(
        _bar_row(label, ci[event]["median_s"], ci_top, f"{fmt_duration(ci[event]['median_s'])} ({ci[event]['count']} runs)")
        for event, label in (("pull_request", "Pull request"), ("push", "Push to <code>main</code>"))
    )

    deploy_rows = "".join(
        f"<tr><td>{_e(fmt_time(d.finished_at))}</td>"
        f'<td><a href="{_e(base)}/commit/{_e(d.sha)}"><code>{_e(d.sha[:7])}</code></a></td>'
        f"<td>{_e(', '.join(sorted(d.services)) or '—')}</td><td>{_e(d.trigger)}</td>"
        f'<td><a href="{_e(base)}/actions/runs/{int(d.run_id)}">run</a></td></tr>'
        for d in reversed(report["deployments"][-15:])
    )
    deploy_table = (
        '<div class="scroll"><table><thead><tr><th>Finished</th><th>Commit</th><th>Deployed</th><th>Trigger</th>'
        f"<th></th></tr></thead><tbody>{deploy_rows}</tbody></table></div>"
        if deploy_rows
        else ""
    )

    deploy_section = f"<h2>Latest deployments</h2>\n{deploy_table}" if deploy_table else ""

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Prendete: delivery metrics</title>
<meta name="description" content="DORA delivery metrics of Prendete, computed from GitHub's own records.">
<style>{PAGE_CSS}</style>
</head>
<body>
<main>
<h1>Prendete: delivery metrics</h1>
<p class="sub">The four DORA metrics of <a href="{_e(base)}">{_e(repo)}</a>, computed from the runs and pull requests GitHub keeps. Last {days} days, up to {_e(fmt_time(report["generated_at"]))}.</p>
<p class="sub">The app: <a href="https://prendete.ar">prendete.ar</a>. This page is rebuilt after every deploy and every Monday.</p>

<section class="cards" aria-label="Metrics">{cards}</section>

<h2>Deployments per day</h2>
{chart}

{deploy_section}

<h2>Lead time, by pull request</h2>
<p class="sub">From the first commit until every service the change touches is running it.</p>
{lead_panel}
{lead_table}

<h2>Context: how long the CI takes</h2>
<p class="sub">Median of the runs that passed. It is most of the lead time.</p>
<div class="panel">{ci_bars}</div>

<h2>How to read these numbers</h2>
<ul class="notes">
<li><b>Deployment frequency</b>: runs of the deploy workflow in which a service was deployed. A manual recovery run counts.</li>
<li><b>Lead time for changes</b>: only pull requests that change something a service runs from. Documentation-only ones never reach production and are left out.</li>
<li><b>Change failure rate</b>: failed deploys plus merged pull requests titled "Revert", over the deployments tried.</li>
<li><b>Recovery time</b>: from a failed deploy until a later deployment of the same service succeeds.</li>
<li><b>History starts with the deploy workflow.</b> Before it Render deployed by itself and left no record.</li>
<li><b>A rollback done in Render's page leaves no trace in GitHub</b>, so the two stability metrics only see failed deploys and reverts.</li>
<li><b>It is a small project with few deployments</b>: these figures are a record that the process is measured, not a trend, and DORA's performance bands do not apply to them.</li>
</ul>
<p>The script is <a href="{_e(base)}/blob/main/scripts/dora.py">scripts/dora.py</a> (with tests); the definitions are in <a href="{_e(base)}/blob/main/DEPLOY.md">DEPLOY.md</a>.</p>

<footer>Generated {_e(fmt_time(report["generated_at"]))} by the DORA metrics workflow.</footer>
</main>
</body>
</html>
"""


def to_jsonable(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (frozenset, set)):
        return sorted(value)
    if isinstance(value, Deployment):
        return {k: to_jsonable(v) for k, v in value.__dict__.items()}
    if isinstance(value, dict):
        return {k: to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v) for v in value]
    return value


# ---------------------------------------------------------------------------------------------------------------
# GitHub


class GitHub:
    def __init__(self, repo: str, token: str):
        self.repo = repo
        self.token = token

    def get(self, path: str, **params: Any) -> Any:
        url = f"{API}/repos/{self.repo}{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        request = urllib.request.Request(
            url,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "dora-metrics-script",
            },
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)

    def pages(self, path: str, key: str | None = None, max_pages: int = 10, **params: Any) -> Iterator[dict[str, Any]]:
        for page in range(1, max_pages + 1):
            data = self.get(path, per_page=100, page=page, **params)
            items = data[key] if key else data
            yield from items
            if len(items) < 100:
                return


def fetch_deployments(gh: GitHub, since: datetime) -> list[Deployment]:
    deployments = []
    for run in gh.pages("/actions/workflows/deploy.yml/runs", key="workflow_runs", status="completed"):
        if parse_time(run["created_at"]) < since:
            break
        if run["conclusion"] not in ("success", "failure"):
            continue
        jobs = gh.get(f"/actions/runs/{run['id']}/jobs")["jobs"]
        deployment = parse_deploy_run(run, jobs)
        if deployment:
            deployments.append(deployment)
    return deployments


def fetch_pull_requests(gh: GitHub, since: datetime) -> list[PullRequest]:
    prs = []
    for pr in gh.pages("/pulls", state="closed", base="main", sort="updated", direction="desc"):
        if parse_time(pr["updated_at"]) < since:
            break
        if not pr.get("merged_at") or parse_time(pr["merged_at"]) < since:
            continue
        commits = list(gh.pages(f"/pulls/{pr['number']}/commits"))
        files = [f["filename"] for f in gh.pages(f"/pulls/{pr['number']}/files")]
        first = min(parse_time(c["commit"]["author"]["date"]) for c in commits) if commits else parse_time(pr["created_at"])
        prs.append(
            PullRequest(
                number=pr["number"],
                title=pr["title"],
                author=pr["user"]["login"],
                merged_at=parse_time(pr["merged_at"]),
                merge_sha=pr["merge_commit_sha"],
                first_commit_at=first,
                files=tuple(files),
            )
        )
    return prs


def fetch_commit_times(gh: GitHub, shas: set[str]) -> dict[str, datetime]:
    return {sha: parse_time(gh.get(f"/commits/{sha}")["commit"]["committer"]["date"]) for sha in sorted(shas)}


def fetch_ci_runs(gh: GitHub, since: datetime) -> list[dict[str, Any]]:
    runs = []
    for run in gh.pages("/actions/workflows/ci.yml/runs", key="workflow_runs", status="completed"):
        if parse_time(run["created_at"]) < since:
            break
        runs.append(run)
    return runs


def find_token() -> str:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token
    try:
        return subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        sys.exit("No token: set GITHUB_TOKEN or sign in with `gh auth login`.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "ghpereiras/prendete"))
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--markdown", help="write the report as Markdown to this file (default: stdout)")
    parser.add_argument("--json", help="write the data as JSON to this file")
    parser.add_argument("--html", help="write the report as a self-contained web page to this file")
    args = parser.parse_args()

    now = datetime.now(timezone.utc)
    since = now - timedelta(days=args.days)
    gh = GitHub(args.repo, find_token())

    deployments = fetch_deployments(gh, since)
    prs = fetch_pull_requests(gh, since)
    shas = {d.sha for d in deployments} | {pr.merge_sha for pr in prs}
    report = build_report(
        repo=args.repo,
        days=args.days,
        now=now,
        deployments=deployments,
        prs=prs,
        commit_times=fetch_commit_times(gh, shas),
        ci_runs=fetch_ci_runs(gh, since),
    )

    markdown = render_markdown(report)
    if args.markdown:
        with open(args.markdown, "w") as f:
            f.write(markdown)
    else:
        print(markdown)
    if args.html:
        os.makedirs(os.path.dirname(args.html) or ".", exist_ok=True)
        with open(args.html, "w") as f:
            f.write(render_html(report))
    if args.json:
        with open(args.json, "w") as f:
            json.dump(to_jsonable(report), f, indent=2)
            f.write("\n")


if __name__ == "__main__":
    main()
