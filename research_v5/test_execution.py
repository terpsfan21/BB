"""Synthetic checks, no access to proprietary inputs or operational data."""
import unittest
import numpy as np
import pandas as pd
from . import execution as e


class ExecutionTests(unittest.TestCase):
    def panel(self):
        date = pd.date_range("2023-11-06", periods=6, freq="7D")
        d = pd.DataFrame(dict(
            date=date, week=date, season=[2024]*3+[2026]*3,
            G=[1,-1,-1.5,1.1,.7,.2], team=[1,-2,1,.9,-1,-.5],
            move_actual=[1,-1,1,0,-1,-1], total=[152,149,150,150,149,150],
            open_over=-110, open_under=130, open_total=150.5,
            mu15=150.5, mu17=150.5, mu19=150.5))
        return d

    def test_partition_threshold_and_sign(self):
        d = self.panel()
        flags = e.groups(d)
        np.testing.assert_array_equal(np.stack([flags[k] for k in e.PARTS]), np.eye(6))
        self.assertEqual(list(d.index[flags["both_same"]]), [0,1])
        self.assertEqual(list(d.index[flags["v3_confirm_sign"]]), [0,1,3])
        self.assertEqual(list(d.index[flags["v4_confirm_sign"]]), [0,1])
        d[["total","move_actual"]] = 0
        for k,v in e.groups(d).items():
            np.testing.assert_array_equal(flags[k],v)

    def test_drift_and_push(self):
        d = self.panel()
        base = e.grade(d, d.G)
        shifted = e.grade(d, d.G, drift=.5)
        np.testing.assert_allclose(base.clv, [1,1,-1,0,-1,-1])
        np.testing.assert_allclose(base.clv-shifted.clv, .5)
        np.testing.assert_allclose(base.roi, [100/110,1.3,1.3,-1,-1,-1])
        np.testing.assert_allclose(shifted.roi, [100/110,1.3,0,-1,-1,-1])
        fixed = e.grade(d, d.G, drift=.5, fixed=-115)
        np.testing.assert_allclose(fixed.roi, [100/115,100/115,0,-1,-1,-1])
        self.assertEqual(e.drawdown(shifted),3)
        np.testing.assert_allclose(base.ev17.iloc[:2], [.5*(100/110-1),.15])

    def test_fair_inversion_with_push_and_missing_price(self):
        close = np.array([142,142.5,137,140])
        over = np.array([-118,-109,116,-110])
        under = np.array([105,-111,-120,np.nan])
        for sd in (15,17,19):
            mu = e.fair_mean(close, over, under, sd)
            a,b = e.win_probs(mu, close, sd)
            p,q = 1/(1+e.pay(over)), 1/(1+e.pay(under))
            np.testing.assert_allclose(a/(a+b), p/(p+q), atol=1e-9)
            self.assertLess(a[0]+b[0], 1)
            self.assertAlmostEqual(a[1]+b[1], 1)
            self.assertTrue(np.isnan(mu[-1]))
        with self.assertRaises(ValueError):
            e.pay(0)

    def test_stratified_bootstrap_and_changed_direction(self):
        d = self.panel()
        d.loc[0, "mu17"] = np.nan
        z = e.grade(d,d.G)
        boot = e.bootstrap(d)
        for w in np.split(boot[1], 2, axis=1):
            np.testing.assert_array_equal(w.sum(axis=1),3)
        metrics, samples = e.summarize(d,z,boot)
        self.assertEqual(metrics["moved"],5)
        self.assertEqual(metrics["priced"],5)
        self.assertAlmostEqual(metrics["accuracy"],.4)
        self.assertAlmostEqual(metrics["balanced"], (.5+1/3)/2)
        self.assertTrue(np.isnan(samples["balanced"]).all())
        a,b = e.metrics(z.iloc[:0],boot)
        self.assertTrue(np.isnan(a["clv"]))
        self.assertTrue(np.isnan(b["clv"]).all())

    def test_equal_season_aggregation(self):
        d = self.panel()
        d["G"] = 1.
        d["team"] = [1,1,.5,1,.5,.5]
        d["move_actual"] = [0,1,2,5,2,2]
        rows = e.standardized(d)
        self.assertAlmostEqual(rows[0]["clv"], (.5-1+5-3)/2)
        self.assertAlmostEqual(rows[1]["clv"],0)

    def test_same_day_settlement(self):
        d = self.panel()
        z = pd.DataFrame(dict(date=d.date,roi=[3,-8,7,1,-1,-1]))
        self.assertEqual(e.drawdown(z),8)
        z.loc[2,"date"] = z.date.iloc[1]
        self.assertEqual(e.drawdown(z),2)

    def test_adjustment_supported_strata(self):
        d = self.panel()
        d["season"] = 2024
        d["week"] = d.week.iloc[0]
        d["G"] = 1.1
        d["team"] = [1,1.2,1.3,.2,.3,.4]
        d["move_actual"] = [1,1,1,.5,.5,.5]
        result = e.matched(d, e.grade(d,d.G), "v3", e.bootstrap(d))
        self.assertEqual(result["matched_only"],3)
        self.assertEqual(result["cells"],1)
        self.assertAlmostEqual(result["clv"],.5)
        self.assertNotIn("clv_lo",result)
        d["G"] = [1.1,1.1,1.1,1.3,1.3,1.3]
        result = e.matched(d, e.grade(d,d.G), "v3", e.bootstrap(d))
        self.assertEqual(result["cells"],0)


if __name__ == "__main__":
    unittest.main()
