from datetime import date, datetime

from villagedrift.report.timeline import position

DAYS = [date(2025, 12, 29), date(2025, 12, 30)]


def test_position_maps_session_window_into_day_cell():
    assert position(datetime(2025, 12, 30, 20, 0), DAYS) == 1.5
    assert position(datetime(2025, 12, 29, 9, 0), DAYS) == 0.03  # before the window: clipped
    assert position(datetime(2025, 12, 29, 23, 30), DAYS) == 0.97  # after it: clipped
