"""全平台共用基準時刻 (南北電錶、校園總覽、規劃模擬、短路、N-1 皆以此時刻為起點)。

= 全校「同一時刻」合計負載最高的時刻 (只看南北兩網皆有完整 24 小時實測的日子):
  2023-05-30 14:00,北 3,486 + 南 1,544 ≈ 5,030 kW。
各網單獨的尖峰在不同天 (北 2023-06-08 14:00 3,512 kW、南 2023-06-07 15:00 1,700 kW),
若各用各的,切換電網時日期會跳、全校合計也不是同一時刻 → 統一用全校尖峰。
tests/test_smoke.py::test_campus_base_timestamp 確認此值與 /api/campus/day-curve 的全校尖峰一致。
"""
CAMPUS_BASE_TIMESTAMP = "2023-05-30 14:00"
CAMPUS_BASE_DAY = CAMPUS_BASE_TIMESTAMP[:10]
CAMPUS_BASE_HOUR = int(CAMPUS_BASE_TIMESTAMP[11:13])
