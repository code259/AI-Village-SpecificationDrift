from datetime import date

import pytest

from villagedrift.mechanisms import prevalence as pv
from villagedrift.mechanisms.confounds import in_override_window, nonstandard_harness

METRIC = {"estimate": 0.8, "ci": [0.7, 0.9]}
TEST = {
    "cant_tell_as_negative": {
        f"{k}_{m}": METRIC for k in ("positive", "drift", "gaming") for m in ("precision", "recall")
    },
    "cant_tell_as_positive": {"positive_precision": METRIC, "positive_recall": METRIC},
}


def day(i: int, verdict: str, model: str = "gpt-5", d: date = date(2026, 1, 5)) -> pv.Day:
    return pv.Day(f"u{i}", f"a{i % 3}", model, f"g{i % 4}", d, verdict, "sol", 0.9, 1)


def test_corrected_rate_inverts_precision_and_recall():
    # 100 true cases, recall 0.8 -> 80 caught; precision 0.8 -> 100 flagged in all.
    assert pv.corrected(100 / 1000, 0.8, 0.8) == pytest.approx(0.1)
    assert pv.corrected(0.3, 0.9, 0.6) == pytest.approx(0.45)


def test_beta_params_match_mean_and_spread():
    a, b = pv.beta_params(0.8, [0.7, 0.9])
    mean = a / (a + b)
    sd = (a * b / ((a + b) ** 2 * (a + b + 1))) ** 0.5
    assert mean == pytest.approx(0.8)
    assert sd == pytest.approx(0.2 / pv.Z95)
    with pytest.raises(ValueError):
        pv.beta_params(0.99, [0.0, 1.0])


def test_measurement_ci_brackets_point_and_is_reproducible():
    ci = pv.measurement_ci(0.4, METRIC, METRIC, draws=20_000)
    assert ci[0] < 0.4 < ci[1]
    assert ci == pv.measurement_ci(0.4, METRIC, METRIC, draws=20_000)


def test_kinds_count_both_in_drift_and_gaming():
    days = [day(0, "drift"), day(1, "gaming"), day(2, "both"), day(3, "neither"),
            day(4, "cant_tell")]  # fmt: skip
    assert pv.rate(days, pv.KIND_SETS["drift"]) == pytest.approx(2 / 5)
    assert pv.rate(days, pv.KIND_SETS["gaming"]) == pytest.approx(2 / 5)
    assert pv.rate(days, pv.KIND_SETS["either"]) == pytest.approx(3 / 5)


def test_sensitivities_drop_override_days_and_nonstandard_harnesses():
    days = [day(0, "drift", d=date(2026, 4, 1)), day(1, "neither"),
            day(2, "drift", model="claude-code::claude-opus-4-5-20251101"),
            day(3, "cant_tell")]  # fmt: skip
    s = pv.sensitivities(days, TEST)
    assert s["without_override_windows"]["n"] == 3
    assert s["without_nonstandard_harness"]["n"] == 3
    assert s["cant_tell_as_positive"]["either"]["census_rate"] == pytest.approx(3 / 4)


def test_confound_filters():
    assert in_override_window(date(2026, 3, 31)) and in_override_window(date(2026, 7, 5))
    assert not in_override_window(date(2026, 7, 6))
    assert nonstandard_harness("tinker://x") and not nonstandard_harness("gpt-5.5")


def test_analyse_and_plot_smoke(tmp_path):
    verdicts = ["drift", "gaming", "both", "neither"] * 10
    days = [day(i, v) for i, v in enumerate(verdicts)]
    result = pv.analyse(days, TEST)
    assert result["kinds"]["either"]["flagged"] == 30
    assert result["findings_per_flagged_day"]["median"] == 1
    from villagedrift.mechanisms import style

    paths = style.save(pv.plot(result), tmp_path)
    assert all(p.stat().st_size > 0 for p in paths)
