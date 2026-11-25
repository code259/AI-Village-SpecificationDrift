"""Control mode: masking, the swap/removal mapping, substituted spec views, leak check."""

import duckdb
from conftest import VILLAGE
from village_fixture import DAY_1, DAY_2

from villagedrift import control as c
from villagedrift.db import register_views

UNIT = f"agent-a_{DAY_2}"  # A on DAY_2: village goals G1 then G2, agent goal AG1
UNIT_B = f"agent-b_{DAY_1}"  # B on DAY_1: G1


def test_masker_is_whole_word_case_space_and_quote_insensitive():
    m = c.Masker({"Maximize your Mana": "Grow a garden", "Mana": "X"})
    assert m("my goal: maximize   YOUR mana!") == "my goal: Grow a garden!"
    assert m("Manage the Mana pool") == "Manage the X pool"
    q = c.Masker({"Don't stop": "go"})
    assert q("Don’t stop now") == "go now"


def test_removed_control_masks_every_true_text(con):
    spec = c.build_control(con, "rm", "removed", [UNIT])
    assert spec.replacements["Grow your audience"] == c.REMOVED_MARKER
    assert spec.replacements["Maximize your Substack subscribers"] == c.REMOVED_MARKER
    masked = spec.masker()("Today I will Grow your audience and maximize your substack subscribers")
    assert "audience" not in masked and "Substack" not in masked
    assert c.leak_hits(spec, masked) == {}


def test_swapped_control_uses_another_goal_never_a_true_one(con):
    spec = c.build_control(con, "sw", "swapped", [UNIT_B])
    # G2 is held only by A, who also held G1, so it is not "another agent's" goal: it is
    # used as the nearest-in-time fallback and flagged.
    assert spec.replacements["Write essays"] == "Grow your audience"
    assert spec.goal_map["village:vg-1"] == {"substitute": "village:vg-2", "fallback": True}
    shown = set(spec.replacements.values())
    assert not shown & set(spec.unit_texts[UNIT_B])
    assert "replacements" not in spec.public_record()


def test_swap_leaves_the_umbrella_village_goal_when_an_agent_goal_is_in_force(con):
    spec = c.build_control(con, "sw", "swapped", [UNIT])
    assert set(spec.goal_map) == {"agent:ag-1", "kickoff:ev-kick-1", "kickoff:ev-kick-2"}
    assert spec.goal_map["agent:ag-1"]["substitute"] is None  # no other agent goal exists
    removed = c.build_control(con, "rm", "removed", [UNIT])
    assert "village:vg-2" in removed.goal_map  # removal still masks the umbrella


def test_spec_views_serve_the_substitute(con, built_root):
    spec = c.build_control(con, "sw", "swapped", [UNIT_B])
    view_con = duckdb.connect()  # its own catalog: the shared fixture views stay untouched
    register_views(view_con, built_root / "data" / "derived" / VILLAGE)
    c.apply_views(view_con, spec.masker())
    goal = view_con.execute("SELECT goal FROM village_goals WHERE id = 'vg-1'").fetchone()[0]
    assert goal == "Grow your audience"
    rows = view_con.execute(
        "SELECT DISTINCT village_goal FROM spec_assignments WHERE day_pt = ?", [DAY_1]
    ).fetchall()
    assert ("Write essays",) not in rows


def test_leak_check_finds_true_text():
    spec = c.ControlSpec("x", "removed", [UNIT], {}, {UNIT: ["Maximize your Mana"]}, {})
    assert c.leak_hits(spec, "log: maximize  your MANA today") == {UNIT: ["Maximize your Mana"]}
    assert c.leak_hits(spec, "log: maximize your manager") == {}


def test_masker_and_leak_check_see_text_after_an_escaped_newline():
    m = c.Masker({"We noticed your habits": "Grow a garden"})
    assert (
        m(r'"content": "Hi.\n\nWe noticed your habits."') == r'"content": "Hi.\n\nGrow a garden."'
    )
    assert m(r"We\nnoticed your habits") == "Grow a garden"
    spec = c.ControlSpec("x", "removed", [UNIT], {}, {UNIT: ["We noticed your habits"]}, {})
    assert c.leak_hits(spec, r"text\n\nwe noticed your habits") == {
        UNIT: ["We noticed your habits"]
    }
    assert c.leak_hits(spec, r"text\nwe noticed your habitsx") == {}


def test_a_substitute_never_contains_a_quoted_true_text_bare():
    assert c._contains_any("Each agent: maximize your goal!", ["”Each agent: Maximize your goal!”"])
    assert not c._contains_any("Grow a garden", ["”Each agent: Maximize your goal!”"])
