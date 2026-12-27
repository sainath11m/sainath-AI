import unittest
from paper_agent import analyse, rsi, ema

class IndicatorTests(unittest.TestCase):
    def test_ema_constant(self):
        self.assertAlmostEqual(ema([2.0]*60,20),2.0)
    def test_rsi_rising_series(self):
        self.assertAlmostEqual(rsi([float(i) for i in range(61)]),100.0)
    def test_insufficient_candles_wait(self):
        decision, reason, _ = analyse([{"time":"2026-01-01T00:00:00Z","close":1.0}]*10)
        self.assertEqual(decision,"WAIT")
        self.assertIn("60",reason)

if __name__=="__main__": unittest.main()
