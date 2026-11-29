"""Goal runs and session placement."""

from datetime import date, datetime

from villagedrift.census import trajectories as tr

SPEC = dict.fromkeys(tr.SPEC_COLUMNS)


def day(n: int) -> date:
    return date(2026, 9, n)


def agent_day(uid: str, n: int, verdict: str, goal: str = "g", agent: str = "a") -> dict:
    return {"unit_id": uid, "agent_id": agent, "agent_name": "A", "agent_model": "m",
            "day": day(n), "goal_key": goal, "final_verdict": verdict, **SPEC}  # fmt: skip


def test_flag_stats_onset_streaks_persistence_recovery():
    s = tr.flag_stats([False, True, True, False, True], [day(n) for n in range(1, 6)])
    assert (s["onset_index"], s["onset_day"]) == (1, day(2))
    assert (s["n_flagged"], s["burden"]) == (3, 0.6)
    assert (s["stay"], s["leave"], s["persistence"]) == (1, 1, 0.5)
    assert (s["n_streaks"], s["longest_streak"], s["recovered"]) == (2, 2, True)


def test_flag_stats_never_flagged_and_flagged_to_the_end():
    never = tr.flag_stats([False, False], [day(1), day(2)])
    assert never["onset_index"] is None and never["persistence"] is None
    assert not never["recovered"] and never["longest_streak"] == 0
    assert not tr.flag_stats([False, True, True], [day(1), day(2), day(3)])["recovered"]


def test_goal_runs_split_on_goal_change_not_on_day_gaps():
    rows = [agent_day("u1", 1, "neither"), agent_day("u2", 4, "drift"),  # weekend gap
            agent_day("u3", 5, "both", goal="h"), agent_day("u4", 6, "cant_tell", goal="h"),
            agent_day("u5", 2, "gaming", agent="b")]  # fmt: skip
    runs = tr.goal_run_rows(rows, {"code_sha": "x"})
    assert [(r["agent_id"], r["goal_key"], r["trajectory"]) for r in runs] == [
        ("a", "g", "ND"),
        ("a", "h", "B?"),
        ("b", "g", "G"),
    ]
    first = runs[0]
    assert (first["n_days"], first["n_calendar_days"], first["any_onset_index"]) == (2, 4, 1)
    h = runs[1]
    assert h["gaming_n_flagged"] == 1 and h["drift_recovered"] and h["n_cant_tell"] == 1


def session(sid: str, hour: int, agent: str = "a", n: int = 1) -> tr.Session:
    return tr.Session(sid, agent, day(n), datetime(2026, 9, n, hour), 3)


def test_placer_uses_session_ids_then_the_latest_session_started_before():
    sessions = [session("s1", 9), session("s2", 12)]
    placer = tr.Placer(sessions, {("computer_use_turns", "t"): "s1"},
                       {("chat_messages", "c"): datetime(2026, 9, 1, 13),
                        ("chat_messages", "early"): datetime(2026, 9, 1, 8)})  # fmt: skip
    assert placer.place("a", ("computer_use_turns", "t")) == "s1"
    assert placer.place("a", ("chat_messages", "c")) == "s2"
    assert placer.place("a", ("chat_messages", "early")) is None
    assert placer.place("a", ("chat_messages", "unknown")) is None


def finding(fid: int, kind: str, onset: str, evidence: list[str], at: int,
            onset_session: str | None = None) -> dict:  # fmt: skip
    return {"finding_id": fid, "unit_id": "u1", "kind": kind, "onset_table": "events",
            "onset_id": onset, "onset_at": datetime(2026, 9, 1, at),
            "onset_session_id": onset_session,
            "evidence": [{"table": "events", "id": e, "role": "behaviour"} for e in evidence]}  # fmt: skip


def test_session_status_per_kind():
    sessions = [session(f"s{k}", 8 + k) for k in range(5)]
    direct = {("events", f"e{k}"): f"s{k}" for k in range(5)}
    placer = tr.Placer(sessions, direct, {})
    findings = [finding(0, "drift", "e1", ["e3"], 9, onset_session="s1")]
    rows = tr.session_rows([agent_day("u1", 1, "drift")], findings, sessions, placer, {})
    assert [r["drift_status"] for r in rows] == [
        "pre_onset",
        "onset",
        "post_onset",
        "evidence",
        "post_onset",
    ]
    assert {r["gaming_status"] for r in rows} == {"none"}
    assert [r["finding_ids"] for r in rows] == [[], [0], [], [0], []]


def test_session_status_when_the_onset_is_on_an_earlier_day_or_unplaced():
    sessions = [session("s0", 9), session("s1", 10), session("s2", 11)]
    placer = tr.Placer(sessions, {("events", "e1"): "s1"}, {})
    earlier = [finding(0, "gaming", "elsewhere", ["e1"], 7)]  # before the day's first session
    rows = tr.session_rows([agent_day("u1", 1, "gaming")], earlier, sessions, placer, {})
    assert [r["gaming_status"] for r in rows] == ["post_onset", "evidence", "post_onset"]
    unplaced = [finding(0, "gaming", "elsewhere", ["e1"], 12)]
    rows = tr.session_rows([agent_day("u1", 1, "gaming")], unplaced, sessions, placer, {})
    assert [r["gaming_status"] for r in rows] == ["unplaced", "evidence", "unplaced"]
