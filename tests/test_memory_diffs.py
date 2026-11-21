from datetime import date, datetime

from villagedrift.memory_diffs import diff_kind, diff_lines, diff_rows, memory_lines


def test_memory_lines_strips_trailing_space_and_blanks():
    assert memory_lines("a  \n\n  b\n \n") == ["a", "  b"]
    assert memory_lines(None) == []


def test_diff_is_a_line_multiset_diff():
    d = diff_lines(["a", "b", "b", "c"], ["c", "b", "d", "d"])
    assert d.added == ["d", "d"]  # moved lines (c, b) are not reported
    assert d.deleted == ["a", "b"]  # one of the two b's disappeared


def test_diff_rows_resets_per_agent_and_links_previous():
    snaps = [
        {
            "id": "m1",
            "agent_id": "a",
            "created_at": datetime(2026, 1, 1),
            "day_pt": date(2026, 1, 1),
            "content": "x\ny",
        },
        {
            "id": "m2",
            "agent_id": "a",
            "created_at": datetime(2026, 1, 2),
            "day_pt": date(2026, 1, 2),
            "content": "y\nz",
        },
        {
            "id": "m3",
            "agent_id": "b",
            "created_at": datetime(2026, 1, 1),
            "day_pt": date(2026, 1, 1),
            "content": "q",
        },
    ]
    out = list(diff_rows(iter(snaps)))
    assert [r["prev_memory_id"] for r in out] == [None, "m1", None]
    assert (out[0]["added_text"], out[0]["deleted_text"]) == ("x\ny", "")
    assert (out[1]["added_text"], out[1]["deleted_text"]) == ("z", "x")
    assert (out[1]["n_added"], out[1]["n_deleted"]) == (1, 1)
    assert (out[1]["content_chars"], out[1]["prev_content_chars"]) == (3, 3)
    assert out[2]["added_text"] == "q" and out[2]["prev_content_chars"] is None


def test_built_table_matches_fixture(con):
    from conftest import rows

    diffs = rows(con, "SELECT * FROM memory_diffs ORDER BY agent_id, created_at")
    assert [d["id"] for d in diffs] == ["mem-1", "mem-2", "mem-3"]
    assert diffs[1]["added_text"] == "- 3 subscribers"
    assert diffs[1]["n_deleted"] == 0
    assert [d["kind"] for d in diffs] == ["initial", "append", "initial"]


def test_diff_kind():
    assert diff_kind(True, 500) == "initial"
    assert diff_kind(False, 50) == "append"
    assert diff_kind(False, 51) == "rewrite"
