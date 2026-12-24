"""Unit checks independent of model outputs."""
import unittest

import numpy as np
import pandas as pd

from .stress import (bankroll, bootstrap, check_frame, grade, losses, paired,
                     payouts, quote_mask, select, adjusted_tests)


def fixture(n=10):
    return pd.DataFrame(dict(
        date=pd.to_datetime(["2026-11-23"]*n), season=2027, espn_id=[str(i) for i in range(n)],
        total=141., line=140., over=-110., under=-110., close_total=142.,
        close_over=-110., close_under=-110., p=.55, v1=1.5))


class MarketTest(unittest.TestCase):
    def test_payout_and_push(self):
        np.testing.assert_allclose(payouts([-115,110]),[100/115,1.1])
        np.testing.assert_allclose(grade([1,-1,1,-1],[140,139,139,141],140,[-110,105,-110,-110]),[0,1.05,-1,-1])
        np.testing.assert_allclose(losses([-110,100,102,105,110],5),[-115,-105,-103,100,105])

    def test_no_invalid_quote_or_duplicate(self):
        d=fixture(4)
        d["over"]=[np.nan,-99,-500,-110]
        self.assertEqual(quote_mask(d).sum(),1)
        d["espn_id"]="1"
        with self.assertRaises(ValueError):
            check_frame(d)
        with self.assertRaises(ValueError):
            check_frame(fixture().assign(date=pd.Timestamp("2027-01-01")))

    def test_edges_are_conditional_and_price_aware(self):
        d=fixture(5)
        d["p"]=[.5,.532,.534,.45,.55]
        d["over"]=[-110,-110,-110,-110,-120]
        e=select(d,"v2")
        self.assertEqual(e.pick.tolist(),[1.,-1.])
        self.assertEqual(e.clv.tolist(),[2.,-2.])
        self.assertEqual(select(d,"v1").shape[0],5)

    def test_risk_order_cap(self):
        a=fixture(50)
        d=select(a,"v2")
        first=[s for s in bankroll(d,"test",True) if s["policy"]=="eighth" and not s["stress_1pt_and_5c"]][0]
        self.assertAlmostEqual(first["max_day_fraction"],.02)
        self.assertAlmostEqual(first["finish"],10000+200*100/110)
        self.assertEqual(first["bets"],4)

    def test_clustering(self):
        a=fixture(80)
        a["date"]=pd.date_range("2026-01-01",periods=80)
        d=select(a,"v2")
        self.assertEqual(bootstrap(d)[0],80)
        self.assertLess(bootstrap(d,weekly=True)[0],13)
        self.assertEqual(paired(d,d,a,"same")["delta_per_opportunity"],0.)

    def test_holm(self):
        got=adjusted_tests([{"week_p":.002},{"week_p":.04},{"week_p":.03},{"week_p":np.nan}])
        np.testing.assert_allclose([row["p_holm"] for row in got],[.006,.06,.06,np.nan])


if __name__=="__main__":
    unittest.main()
