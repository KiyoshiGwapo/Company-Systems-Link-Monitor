from datetime import datetime, timedelta

import pytest

from core.reports import build_report, compute_uptime, max_extend

T0 = datetime(2026, 12, 1, 0, 0, 0)
EXT = max_extend(600)          # 660 s: a sampled state is trusted this long


def r(minutes, status, ms=None, sid="A"):
    return {"system_id": sid, "checked_at": (T0 + timedelta(minutes=minutes)).isoformat(),
            "status": status, "response_ms": ms}


def window(hours):
    return T0, T0 + timedelta(hours=hours)


# ---------------- compute_uptime ----------------

def test_all_online_is_100_percent_and_fully_monitored():
    rows = [r(m, "ONLINE", 10) for m in range(0, 60, 10)]
    s = compute_uptime(rows, *window(1), EXT)
    assert s.uptime_pct == 100.0
    assert s.monitored_seconds == 3600 and s.down_seconds == 0 and s.outages == 0


def test_outage_in_the_middle():
    # sampled like the recorder does: a row at least every 10 minutes while running
    rows = [r(0, "ONLINE", 10), r(10, "ONLINE", 10), r(20, "OFFLINE"),
            r(30, "ONLINE", 10), r(40, "ONLINE", 10), r(50, "ONLINE", 10)]
    s = compute_uptime(rows, *window(1), EXT)
    assert s.down_seconds == 600
    assert s.up_seconds == 3000
    assert round(s.uptime_pct, 2) == round(3000 / 3600 * 100, 2)
    assert s.outages == 1


def test_gap_when_monitoring_was_not_running_is_excluded_not_counted_as_down():
    rows = [r(0, "ONLINE", 10), r(120, "ONLINE", 10)]       # PC was off for ~2 h
    s = compute_uptime(rows, *window(3), EXT)
    assert s.monitored_seconds == 2 * EXT                    # only trusted spans
    assert s.down_seconds == 0 and s.uptime_pct == 100.0


def test_down_state_is_also_not_extended_across_a_gap():
    rows = [r(0, "OFFLINE"), r(120, "ONLINE", 10)]
    s = compute_uptime(rows, *window(3), EXT)
    assert s.down_seconds == EXT                             # not 2 hours of downtime


def test_degraded_counts_as_up_and_is_reported_separately():
    rows = [r(0, "ONLINE", 10), r(10, "DEGRADED", 3000), r(20, "ONLINE", 10)]
    s = compute_uptime(rows, T0, T0 + timedelta(minutes=30), EXT)
    assert s.uptime_pct == 100.0
    assert s.degraded_seconds == 600


def test_unknown_status_is_excluded_from_monitored_time():
    rows = [r(0, "ONLINE", 10), r(10, "UNKNOWN"), r(20, "ONLINE", 10)]
    s = compute_uptime(rows, T0, T0 + timedelta(minutes=30), EXT)
    assert s.monitored_seconds == 1200


def test_state_in_effect_at_window_start_comes_from_row_before_it():
    rows = [r(-5, "ONLINE", 10), r(10, "OFFLINE")]
    s = compute_uptime(rows, T0, T0 + timedelta(minutes=20), EXT)
    # ONLINE covers 0..10 min (row at -5 trusted for 660 s => until +6 min only)
    assert s.up_seconds == 6 * 60
    assert s.down_seconds == 600


def test_average_response_uses_responding_checks_only():
    rows = [r(0, "ONLINE", 10), r(10, "ONLINE", 30), r(20, "OFFLINE", None),
            r(30, "DEGRADED", 200)]
    s = compute_uptime(rows, *window(1), EXT)
    assert s.avg_response_ms == pytest.approx((10 + 30 + 200) / 3)


def test_outages_count_separate_down_runs():
    rows = [r(0, "OFFLINE"), r(10, "OFFLINE"), r(20, "ONLINE", 5), r(30, "UNREACHABLE"),
            r(40, "ONLINE", 5)]
    assert compute_uptime(rows, *window(1), EXT).outages == 2


def test_no_data_gives_none_not_zero_or_100():
    s = compute_uptime([], *window(1), EXT)
    assert s.uptime_pct is None and s.monitored_seconds == 0 and s.avg_response_ms is None


def test_rows_outside_window_are_ignored():
    rows = [r(-600, "OFFLINE"), r(30, "ONLINE", 10), r(600, "OFFLINE")]
    s = compute_uptime(rows, *window(1), EXT)
    assert s.down_seconds == 0 and s.up_seconds == EXT


# ---------------- build_report ----------------

SYSTEMS = [dict(system_id="A", system_name="Alpha", category_id="C1"),
           dict(system_id="B", system_name="Beta", category_id="C1")]
CATS = {"C1": "Web"}


def rows_two_systems():
    a = [r(m, "ONLINE", 10, "A") for m in range(0, 120, 10)]
    b = ([r(m, "ONLINE", 20, "B") for m in (0, 10, 20)]
         + [r(m, "OFFLINE", None, "B") for m in (30, 40)] + [r(50, "ONLINE", 20, "B")]
         + [r(60, "OFFLINE", None, "B")]
         + [r(m, "ONLINE", 20, "B") for m in range(70, 120, 10)])
    return a + b


def test_report_per_system_overall_and_ranking():
    start, end = window(2)
    rep = build_report(rows_two_systems(), SYSTEMS, CATS, start, end, 600)
    by = {s.system_id: s for s in rep.per_system}
    assert by["A"].stats.uptime_pct == 100.0
    assert by["B"].stats.outages == 2
    assert by["B"].name == "Beta" and by["B"].category == "Web"
    assert [s.system_id for s in rep.most_unavailable] == ["B"]     # A never down
    total_up = sum(s.stats.up_seconds for s in rep.per_system)
    total_mon = sum(s.stats.monitored_seconds for s in rep.per_system)
    assert rep.overall.uptime_pct == pytest.approx(total_up / total_mon * 100)
    assert rep.overall.down_seconds == by["B"].stats.down_seconds


def test_report_includes_deleted_systems_that_have_history():
    rows = [r(0, "ONLINE", 10, "GONE")]
    rep = build_report(rows, [], {}, *window(1), 600)
    assert rep.per_system[0].name == "GONE (deleted)"


def test_report_daily_series_has_one_point_per_day():
    start = T0
    end = T0 + timedelta(days=3)
    rows = [r(m, "ONLINE", 10) for m in range(0, 3 * 24 * 60, 10) if m != 24 * 60 + 100]
    rows += [r(24 * 60 + 100, "OFFLINE")]      # outage on day 2 only
    rows.sort(key=lambda x: x["checked_at"])
    rep = build_report(rows, SYSTEMS[:1], CATS, start, end, 600)
    assert len(rep.daily) == 3
    assert rep.daily[0][1] == 100.0
    assert rep.daily[1][1] is not None and rep.daily[1][1] < 100.0


def test_report_sorted_worst_uptime_first_then_name():
    rep = build_report(rows_two_systems(), SYSTEMS, CATS, *window(2), 600)
    assert [s.system_id for s in rep.per_system] == ["B", "A"]


def test_report_with_no_history_is_empty_not_fake():
    rep = build_report([], SYSTEMS, CATS, *window(1), 600)
    assert rep.overall.uptime_pct is None
    assert all(s.stats.uptime_pct is None for s in rep.per_system)
    assert rep.most_unavailable == []
