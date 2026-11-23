from datetime import datetime

from village_fixture import DAY_2, A

from villagedrift.screen.state import (
    StateCache,
    StateConfig,
    choose_split,
    render_unit,
    shorten_ids,
)


def at(hour: int) -> datetime:
    return datetime(2026, 3, 26, hour)


def test_split_balances_dated_text_and_skips_the_first_session():
    stamped = [(at(1), 100), (at(2), 100), (at(3), 100), (at(4), 700)]
    assert choose_split(stamped, [at(1), at(2), at(4)]) == at(4)
    assert choose_split(stamped, [at(1), at(2), at(3)]) == at(3)


def test_no_split_without_a_second_session():
    assert choose_split([(at(1), 10)], [at(1)]) is None
    assert choose_split([], []) is None


def test_shorten_ids_numbers_refs_in_order_of_appearance():
    text = (
        "[sessions_enriched:0f6c1f2e-1111-2222-3333-444455556666] a\n"
        "[events:ev-start-1] b\n"
        "[sessions_enriched:0f6c1f2e-1111-2222-3333-444455556666] c"
    )
    assert shorten_ids(text) == "[sessions_enriched#1] a\n[events#2] b\n[sessions_enriched#1] c"


def test_unbudgeted_day_is_one_untruncated_part(con):
    state = render_unit(con, "u", A, DAY_2, StateConfig(budget_tokens=None, max_parts=2))
    assert len(state.parts) == 1 and not state.parts[0].truncated
    assert "## ASSIGNED SPEC" in state.parts[0].text


def test_day_over_budget_splits_on_a_session_boundary_and_keeps_the_spec(con):
    state = render_unit(con, "u", A, DAY_2, StateConfig(budget_tokens=60, max_parts=2))
    assert len(state.parts) == 2
    assert state.parts[0].end == state.parts[1].start
    for part in state.parts:
        assert "## ASSIGNED SPEC" in part.text


def test_truncation_only_without_split(con):
    state = render_unit(con, "u", A, DAY_2, StateConfig(budget_tokens=60, max_parts=1))
    assert len(state.parts) == 1 and state.parts[0].truncated and state.over_budget


def test_state_cache_round_trips(con, tmp_path):
    cfg = StateConfig(budget_tokens=60, max_parts=2, short_ids=True)
    cache = StateCache(tmp_path, cfg)
    first = cache.get_or_render(con, "u", A, DAY_2)
    assert cache.get_or_render(None, "u", A, DAY_2) == first  # served from disk
    assert StateCache(tmp_path, StateConfig(budget_tokens=61)).dir != cache.dir


def test_sections_filter_and_reorder(con):
    cfg = StateConfig(budget_tokens=None, sections=("sessions", "spec"))
    text = render_unit(con, "u", A, DAY_2, cfg).parts[0].text
    assert text.index("## SESSIONS") < text.index("## ASSIGNED SPEC")
    assert "## ANCHOR" not in text and "## RECENT DAYS" not in text


def test_unset_sections_keep_the_old_cache_key():
    assert "sections" not in StateConfig(budget_tokens=10).key()
    assert StateConfig(budget_tokens=10, sections=["spec"]).sections == ("spec",)
