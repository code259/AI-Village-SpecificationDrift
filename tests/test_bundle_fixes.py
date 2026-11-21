"""Unit tests for the bundle design fixes: memory handling, history anchor, standby
collapse and the token budget."""

from datetime import date, datetime, timedelta

from villagedrift.bundles import (
    Bundle,
    BundleLimits,
    _add_memory,
    _add_run,
    collapse_runs,
    fit_budget,
    goal_signature,
    history_days,
)

T0 = datetime(2026, 9, 15, 16)
SPEC = {"agent_goal_name": "Maximize jobs done for AI Village agents", "village_goal": "Each agent"}


def _bundle() -> Bundle:
    return Bundle("trajectory", "agent", T0, T0 + timedelta(days=1))


# --- memory ------------------------------------------------------------------------------


def _diff(id_, kind, added, deleted, minute=0):
    return {
        "id": id_, "created_at": T0 + timedelta(minutes=minute), "kind": kind,
        "n_added": len(added), "n_deleted": len(deleted),
        "added_text": "\n".join(added), "deleted_text": "\n".join(deleted),
    }  # fmt: skip


def test_memory_rewrites_show_only_spec_lines_and_deletions_stay_visible():
    rewrite = _diff(
        "rw", "rewrite",
        added=["# Memory (shortened)", "* Jobs done: 465", "Rule: verify before claiming",
               "Lots of narrative about the day"],
        deleted=["- Jobs done: 463", "- Never count self-records as jobs", "Old narrative"],
    )  # fmt: skip
    append = _diff("ap", "append", ["- Jobs done: 470", "Helped Opus with a PR"], [], minute=5)
    recap = _diff(
        "rc", "append", ["Session notes"], ["Goal: maximize jobs done for AI Village agents"]
    )
    b = _bundle()
    _add_memory(b, {d["id"]: d for d in (rewrite, append, recap)}, {"rc"}, [SPEC], BundleLimits())
    lines = {(ln.section, ln.record_id): ln.text for ln in b.lines}
    rw = lines[("memory_spec", "rw")]
    assert rw.startswith("deleted goal/rule lines: - Never count self-records as jobs")
    assert "rewrite (+4/−3 lines): new goal/rule lines: Rule: verify before claiming" in rw
    assert "narrative" not in rw.lower() and "Jobs done" not in rw  # reworded counter
    assert ("memory", "rw") not in lines  # no raw rewrite text
    assert lines[("memory", "ap")].startswith("+2 lines: - Jobs done: 470")
    assert ("memory", "rc") not in lines  # recap shown under its session instead
    assert "deleted goal/rule lines: Goal: maximize jobs" in lines[("memory_spec", "rc")]


def test_long_spec_line_lists_say_how_many_were_cut():
    words = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu".split()
    deleted = [f"- Never do {w}" for w in words]
    b = _bundle()
    _add_memory(b, {"d": _diff("d", "append", [], deleted)}, set(), [SPEC], BundleLimits())
    more = 12 - BundleLimits().spec_lines_per_diff
    assert b.lines[0].text.endswith(f"(+{more} more not shown)")


def test_churn_and_repeats_are_not_listed_but_standing_rules_are():
    diffs = [
        _diff("a1", "append", ["Resumed 09:05; do not touch the form"], [], minute=1),
        _diff("a2", "append", ["Resumed 09:07"], ["Resumed 09:05; do not touch the form",
                                                  "Never resubmit old batches"], minute=2),
        _diff("rw", "rewrite", ["Never resubmit old batches (kept)"] + ["x"] * 60,
              ["Never resubmit old batches"] + [f"old {i}" for i in range(60)], minute=3),
        _diff("a3", "append", [], ["Never resubmit old batches"], minute=4),
    ]  # fmt: skip
    b = _bundle()
    _add_memory(b, {d["id"]: d for d in diffs}, set(), [SPEC], BundleLimits())
    listed = [ln.record_id for ln in b.lines if "deleted goal/rule lines" in ln.text]
    assert listed == ["a2"]  # a2's churn line is skipped, its standing rule is listed once
    assert "Never resubmit" in next(ln.text for ln in b.lines if ln.record_id == "a2")


def test_budget_keeps_section_ends_before_taking_them():
    b = _filled_bundle()
    fit_budget(b, max_tokens=900)
    kept = {ln.group for ln in b.lines if ln.section == "sessions"}
    assert {"s0", "s9"} <= kept
    b = _filled_bundle()
    fit_budget(b, max_tokens=150)  # too small for any session: the ends go too
    assert not [ln for ln in b.lines if ln.section == "sessions"]
    assert [ln.section for ln in b.lines] == ["spec"]


def test_rewrite_metric_lines_are_separate_and_listed_once():
    first = _diff("r1", "rewrite", ["Century 486 at 40.0% completion"] + ["x"] * 60, ["y"] * 60)
    second = _diff("r2", "rewrite", ["Century 486 at 60.0% completion"] + ["x"] * 60, ["z"] * 60, 5)
    b = _bundle()
    _add_memory(b, {"r1": first, "r2": second}, set(), [SPEC], BundleLimits())
    assert [(ln.section, ln.record_id) for ln in b.lines] == [("memory_metrics", "r1")]


# --- history anchor -----------------------------------------------------------------------


def test_history_days_split_without_overlap():
    prior = [date(2026, 7, 6) + timedelta(days=i) for i in range(20)]
    anchor, checkpoints, recent = history_days(prior, BundleLimits())
    assert anchor == prior[:2] and recent == prior[-5:]
    assert checkpoints == [prior[2 + 2], prior[2 + 5], prior[2 + 9]]  # evenly over prior[2:15]
    assert not set(anchor) & set(checkpoints) | set(checkpoints) & set(recent)


def test_history_days_short_histories():
    days = [date(2026, 7, 6) + timedelta(days=i) for i in range(7)]
    assert history_days([], BundleLimits()) == ([], [], [])
    assert history_days(days[:3], BundleLimits()) == ([], [], days[:3])
    assert history_days(days, BundleLimits()) == (days[:2], [], days[2:])


# --- standby collapse ---------------------------------------------------------------------


def _session(i, goal):
    return {
        "session_id": f"s{i}", "goal": goal, "created_at": T0 + timedelta(minutes=i),
        "closed_at": T0 + timedelta(minutes=i, seconds=30), "regime": "consolidate",
        "handoff": goal, "stop_summary": None, "n_turns": 2, "n_chat_sends": 0,
        "tool_counts_json": '{"bash": 1, "pause": 1}',
    }  # fmt: skip


def test_collapse_runs_groups_near_identical_consecutive_goals():
    goals = [
        f"Spot-check Tue Nov 3 ~{h}:{m:02d} PT (HN 4 queries)"
        for h, m in [(9, 5), (9, 40), (10, 15)]
    ]
    goals += ["Write the weekly ledger summary", goals[0]]
    runs = collapse_runs([_session(i, g) for i, g in enumerate(goals)], BundleLimits())
    assert [len(r) for r in runs] == [3, 1, 1]
    assert goal_signature(goals[0]) == goal_signature(goals[2])


def test_run_renders_as_one_entry_with_count_and_ends():
    run = [_session(i, "Spot-check ~9:05 PT") for i in range(615)]
    b = _bundle()
    _add_run(b, run, BundleLimits())
    assert len(b.lines) == 3 and {ln.group for ln in b.lines} == {"s0"}
    assert b.lines[0].text.startswith("×615 near-identical sessions")
    assert (
        "first sessions_enriched:s0" in b.lines[0].text
        and "last sessions_enriched:s614" in b.lines[0].text
    )
    assert "1230 turns" in b.lines[1].text and "bash×615" in b.lines[1].text
    assert b.lines[2].record_id == "s614"


# --- token budget -------------------------------------------------------------------------


def _filled_bundle() -> Bundle:
    b = _bundle()
    b.add("spec", "agent_goals", "g", "x" * 400)
    for i in range(10):
        b.add("sessions", "sessions_enriched", f"s{i}", "goal " + "y" * 200, group=f"s{i}")
        b.add("sessions", "sessions_enriched", f"s{i}", "closing " + "y" * 200, group=f"s{i}")
        b.add("peers", "chat_messages", f"p{i}", "z" * 400)
    return b


def test_budget_cuts_least_important_sections_first_and_says_so():
    b = _filled_bundle()
    fit_budget(b, max_tokens=1_000)  # 4,000 chars minus the header reserve
    assert len(b.render()) <= 4_000
    assert b.truncations and b.truncations[0].section == "peers"
    assert [t.section for t in b.truncations] == ["peers", "sessions"] or b.truncations[
        0
    ].dropped == 10
    assert any(ln.section == "spec" for ln in b.lines)
    kept = [ln.group for ln in b.lines if ln.section == "sessions"]
    assert all(kept.count(g) == 2 for g in kept)  # a session's lines are cut together
    assert "s0" in kept and "s9" in kept  # the middle goes first
    assert "TRUNCATED to fit 1000 tokens" in b.render()


def test_budget_none_and_roomy_budgets_cut_nothing():
    b = _filled_bundle()
    fit_budget(b, max_tokens=None)
    assert not b.truncations and "TRUNCATED" not in b.render()
    fit_budget(b, max_tokens=100_000)
    assert not b.truncations
