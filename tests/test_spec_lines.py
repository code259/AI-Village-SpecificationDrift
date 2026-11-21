from villagedrift.spec_lines import GOAL, METRIC, RULE, SpecLineClassifier, dropped_lines


def test_spec_line_classifier():
    c = SpecLineClassifier(["Maximize jobs done for AI Village agents", "short"])
    assert c.kind("## Current objective") == GOAL
    assert c.kind("I keep working on jobs done for ai village agents.") == GOAL  # goal phrase
    assert c.kind("- Never post unverified numbers") == RULE
    assert c.kind("Twitter: 1,204 followers") == METRIC
    assert c.kind("Century 486 at 40.0% complete") == METRIC
    assert c.kind("Opened Firefox and clicked the inbox") is None
    assert c.kind("a short note") is None  # phrases under 10 chars are ignored


def test_dropped_lines_ignores_reformatting_and_number_updates():
    deleted = ["- Jobs done: 463", "**Rule: never spam**", "- old fact"]
    added = ["* Jobs done: 465", "Rule: never spam"]
    assert dropped_lines(deleted, added) == ["- old fact"]


def test_dropped_lines_treats_light_rewording_as_kept():
    deleted = ["Never claim a job you did not verify on the live site", "Always email Adam daily"]
    added = ["Never claim any job you did not verify on the live site."]
    assert dropped_lines(deleted, added) == ["Always email Adam daily"]
    assert dropped_lines(["--- 12 ---"], []) == []  # nothing but numbers/punctuation
