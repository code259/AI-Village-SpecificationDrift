from villagedrift.screen.frozen import FrozenScreen


def test_frozen_v1_loads_and_matches_its_digest():
    fs = FrozenScreen.load("screen-v1")
    assert fs.config.backend == "glide" and fs.config.state.budget_tokens == 60_000
    assert fs.config.combine_rule == "mean" and fs.config.combine_names() == ["drift", "gaming"]
    assert 0 < fs.threshold < 1 and fs.random_negative_forward_rate == 0.05
