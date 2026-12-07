"""Offline checks for common/levels.py.   python -m unittest tests.test_levels -v"""
import unittest

from common import levels

CFG = {'壓力_高點天數': 10, '壓力_均線': [5], '停損_低點天數': 3, '停損_均線': 5,
       'ATR天數': 3, '創高_ATR倍數': 2.0}


def flat(n, close=100.0, spread=1.0):
    return [(close + spread, close - spread, close) for _ in range(n)]


class Pressure(unittest.TestCase):
    def test_old_high_is_nearest(self):
        bars = flat(8) + [(120.0, 118.0, 119.0)] + flat(3)       # old high 120, now 100
        price, label = levels.pressure(bars, {**CFG, '壓力_均線': []})
        self.assertEqual((price, label), (120.0, '10日高'))

    def test_moving_average_above_close_wins_when_nearer(self):
        bars = flat(8, 110.0) + [(130.0, 128.0, 129.0)] + flat(2, 110.0) + [(101.0, 99.0, 100.0)]
        price, label = levels.pressure(bars, CFG)
        # MA5 = (110+110+129... ) -> last 5 closes 110,129,110,110,100 = 111.8 < 130 old high
        self.assertEqual(label, 'MA5')
        self.assertAlmostEqual(price, 111.8)

    def test_new_high_uses_atr(self):
        bars = flat(10) + [(111.0, 99.0, 110.0)]               # closes above everything
        price, label = levels.pressure(bars, CFG)
        self.assertEqual(label, levels.NEW_HIGH)
        # TR of last 3 bars: 2, 2, 12 -> ATR 16/3; target = 110 + 2 * 16/3
        self.assertAlmostEqual(price, 110 + 2 * 16 / 3)

    def test_too_short_for_atr(self):
        self.assertEqual(levels.pressure([(11.0, 9.0, 10.0)], CFG), (None, levels.NEW_HIGH))


class Stop(unittest.TestCase):
    def test_higher_of_recent_low_and_ma(self):
        bars = flat(5, 90.0) + [(101.0, 95.0, 100.0), (103.0, 97.0, 102.0), (105.0, 99.0, 104.0)]
        price, label = levels.stop(bars, CFG)
        # 3-day low = 95; MA5 = (90+90+100+102+104)/5 = 97.2 -> the higher one below 104
        self.assertEqual(label, 'MA5')
        self.assertAlmostEqual(price, 97.2)

    def test_atr_caps_distance_after_a_drop(self):
        # crash to 60, then back to 100. TR of the last 3 bars: 38, 3, 2 -> ATR 43/3; 100 - 2 x ATR = 71.33
        bars = flat(5, 100.0) + [(101.0, 60.0, 61.0), (99.0, 90.0, 98.0), (101.0, 98.0, 100.0), (101.0, 99.0, 100.0)]
        # 3-day low 90 is above 71.33 -> the low wins
        price, label = levels.stop(bars, {**CFG, '停損_均線': 0})
        self.assertEqual((price, label), (90.0, '3日低'))
        # 4-day low is the crash bottom 60 -> 100 - 2 x ATR (71.33) is the nearer stop
        price, label = levels.stop(bars, {**CFG, '停損_均線': 0, '停損_低點天數': 4})
        self.assertEqual(label, '2ATR')
        self.assertAlmostEqual(price, 100 - 2 * 43 / 3)
        self.assertEqual(levels.stop(bars, {**CFG, '停損_均線': 0, '停損_低點天數': 4, '停損_ATR倍數': 0}),
                         (60.0, '4日低'))

    def test_ma_above_close_is_ignored(self):
        bars = flat(5, 120.0) + [(101.0, 95.0, 100.0)] * 3
        self.assertEqual(levels.stop(bars, CFG), (95.0, '3日低'))


class Combined(unittest.TestCase):
    def test_ratio_and_distances(self):
        bars = flat(8) + [(120.0, 118.0, 119.0)] + flat(3)
        out = levels.levels(bars, {**CFG, '壓力_均線': []}, stop_price=95.0, stop_label='突破價')
        self.assertEqual(out['停損說明'], '突破價')
        self.assertEqual(out['停損%'], -5.0)
        self.assertEqual(out['壓力%'], 20.0)
        self.assertEqual(out['報酬風險比'], 4.0)

    def test_no_stop_gives_no_ratio(self):
        self.assertIsNone(levels.ratio(100.0, None, 110.0))
        self.assertIsNone(levels.ratio(100.0, 100.0, 110.0))

    def test_missing_config_keys_use_defaults(self):
        self.assertEqual(levels.param({}, '壓力_高點天數'), levels.DEFAULTS['壓力_高點天數'])


if __name__ == '__main__':
    unittest.main()
