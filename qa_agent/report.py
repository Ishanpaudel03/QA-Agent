"""Turns a CaseResult into report.json (for machines) and report.md (for people),
and a whole run into summary.md plus one bug log (bugs.md + bugs.csv)."""

from __future__ import annotations

import csv
import json
from dataclasses import asdict
from pathlib import Path

from .agent import CaseResult

ICON = {"PASS": "✅ PASS", "FAIL": "❌ FAIL", "BLOCKED": "⚠️ BLOCKED"}
SEVERITY_ORDER = ["critical", "major", "minor", "trivial", "unrated"]
BUG_COLUMNS = ["severity", "title", "test", "source", "url", "steps_to_reproduce",
               "expected", "actual", "evidence", "screenshot"]


def _cell(s) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


def write_case_report(r: CaseResult, case_dir: Path) -> Path:
    case_dir.mkdir(parents=True, exist_ok=True)

    data = asdict(r)
    data["case"] = {"title": r.case.title, "url": r.case.url, "file": str(r.case.path)}
    (case_dir / "report.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    md = [
        f"# {r.case.title}",
        "",
        f"**Verdict:** {ICON.get(r.verdict, r.verdict)}  ",
        f"**URL:** {r.case.url}  ",
        f"**Model:** {r.model} · **Steps:** {len(r.steps)} · **Duration:** {r.duration_s}s · "
        f"**Tokens:** {r.input_tokens:,} in / {r.output_tokens:,} out",
        "",
        "## Summary",
        r.summary or "(none)",
    ]

    if r.checks:
        md += ["", "## Checks", "", "| | Expected | Actual | Evidence |", "|---|---|---|---|"]
        for c in r.checks:
            md.append(f"| {'✅' if c.get('passed') else '❌'} | {_cell(c.get('expected', ''))} | "
                      f"{_cell(c.get('actual', ''))} | {_cell(c.get('evidence', ''))} |")

    if r.bugs:
        md += ["", "## Bugs found"]
        for b in r.bugs:
            md += ["", f"### {b.get('title', 'Untitled')} ({b.get('severity', '?')})", "", "**Steps to reproduce**"]
            md += [f"{i}. {s}" for i, s in enumerate(b.get("steps_to_reproduce", []), 1)]
            md += ["", f"**Expected:** {b.get('expected', '')}  ", f"**Actual:** {b.get('actual', '')}"]

    if r.events:
        md += ["", "## Console / network / dialog events"]
        md += [f"- `{e['kind']}` {e['text']}" for e in r.events]

    md += ["", "## Step log"]
    for s in r.steps:
        if s.thought:
            md += ["", f"> {s.thought}"]
        md += ["", f"**{s.n}. `{s.action}` `{json.dumps(s.args, ensure_ascii=False)}`** → {s.result}"]
        if s.screenshot:
            md.append(f"![step {s.n}]({s.screenshot})")

    path = case_dir / "report.md"
    path.write_text("\n".join(md) + "\n", encoding="utf-8")
    return path


def write_run_summary(results: list[CaseResult], run_dir: Path) -> Path:
    lines = ["# QA run summary", "", "| Verdict | Test | Steps | Bugs | Report |", "|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {ICON.get(r.verdict, r.verdict)} | {_cell(r.case.title)} | {len(r.steps)} | "
                     f"{len(r.bugs)} | [report]({r.case.slug}/report.md) |")
    counts = {v: sum(r.verdict == v for r in results) for v in ICON}
    tokens_in = sum(r.input_tokens for r in results)
    tokens_out = sum(r.output_tokens for r in results)
    lines += ["", f"**{counts['PASS']} passed, {counts['FAIL']} failed, {counts['BLOCKED']} blocked** · "
                  f"{tokens_in:,} input / {tokens_out:,} output tokens"]
    path = run_dir / "summary.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def collect_bugs(results: list[CaseResult]) -> list[dict]:
    """Every bug in the run as flat rows: the agent's own reports plus auto-detected
    console/JS/network errors (each distinct error once per test)."""
    rows = []
    for r in results:
        for b in r.bugs:
            shot = b.get("screenshot")
            rows.append({
                "severity": b.get("severity", "unrated"),
                "title": b.get("title", "Untitled"),
                "test": r.case.title,
                "source": "agent",
                "url": b.get("url", ""),
                "steps_to_reproduce": b.get("steps_to_reproduce", []),
                "expected": b.get("expected", ""),
                "actual": b.get("actual", ""),
                "evidence": b.get("evidence", ""),
                "screenshot": f"{r.case.slug}/{shot}" if shot else "",
            })
        seen = set()
        for e in r.events:
            if e["kind"] == "dialog" or e["text"] in seen:
                continue  # dialogs are normal UI; the agent judges those
            seen.add(e["text"])
            rows.append({
                "severity": "unrated", "title": f"[{e['kind']}] {e['text'][:120]}",
                "test": r.case.title, "source": "auto-detected", "url": "",
                "steps_to_reproduce": [], "expected": "", "actual": e["text"], "evidence": "", "screenshot": "",
            })
    rank = {s: i for i, s in enumerate(SEVERITY_ORDER)}
    rows.sort(key=lambda b: (rank.get(b["severity"], len(rank)), b["source"] != "agent"))
    return rows


def write_bug_log(results: list[CaseResult], run_dir: Path) -> tuple[Path, Path]:
    """bugs.md for reading, bugs.csv for Excel/Sheets or importing into Jira/ClickUp."""
    rows = collect_bugs(results)
    run_dir.mkdir(parents=True, exist_ok=True)

    csv_path = run_dir / "bugs.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=BUG_COLUMNS)
        w.writeheader()
        for b in rows:
            w.writerow({**b, "steps_to_reproduce": "\n".join(
                f"{i}. {s}" for i, s in enumerate(b["steps_to_reproduce"], 1))})

    agent_bugs = [b for b in rows if b["source"] == "agent"]
    auto = [b for b in rows if b["source"] != "agent"]
    md = ["# Bug log", "",
          f"**{len(agent_bugs)} bug(s) reported by the agent, {len(auto)} auto-detected error(s).**  ",
          "Agent findings are candidates: check the evidence and screenshot before filing."]
    for b in agent_bugs:
        md += ["", f"## [{b['severity']}] {b['title']}", "", f"**Test:** {b['test']}  "]
        if b["url"]:
            md.append(f"**URL:** {b['url']}  ")
        if b["steps_to_reproduce"]:
            md += ["", "**Steps to reproduce**"]
            md += [f"{i}. {s}" for i, s in enumerate(b["steps_to_reproduce"], 1)]
        md += ["", f"**Expected:** {b['expected']}  ", f"**Actual:** {b['actual']}"]
        if b["evidence"]:
            md.append(f"**Evidence:** {b['evidence']}")
        if b["screenshot"]:
            md += ["", f"![screenshot]({b['screenshot']})"]
    if auto:
        md += ["", "## Auto-detected console / network errors", "", "| Test | Error |", "|---|---|"]
        md += [f"| {_cell(b['test'])} | {_cell(b['actual'])} |" for b in auto]

    md_path = run_dir / "bugs.md"
    md_path.write_text("\n".join(md) + "\n", encoding="utf-8")
    return md_path, csv_path
