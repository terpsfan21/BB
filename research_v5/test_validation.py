import unittest

import numpy as np
import pandas as pd

from research_v5.validation import replay, score, composition


def fixture():
    return pd.DataFrame(dict(
        date=pd.to_datetime(["2023-12-03","2023-12-04","2023-12-11","2023-12-12"]),
        rowid=np.arange(4), book="DraftKings", season=2024,
        team1=["A","C","A","D"], team2=["B","D","C","B"],
        G=[1.,-1.,1.,-1.], weekly=[1.,1.,1.,-1.], team=[1.,1.,-1.,-1.],
        move_actual=[2.,-1.,-3.,0.]))


class ValidationTests(unittest.TestCase):
    def test_strict_embargo_and_future_mutation(self):
        d = fixture()
        r = replay(d)
        self.assertEqual(r.history.to_list(), [0,0,1,1])
        self.assertGreater(r.team[2], r.weekly[2])
        self.assertEqual(r.weekly[0], d.G[0])
        d.loc[1:, "move_actual"] = 100
        pd.testing.assert_frame_equal(r, replay(d))

    def test_quarantine_history_only(self):
        d = fixture()
        d.loc[0, "move_actual"] = 30
        r = replay(d, quarantine=True)
        self.assertTrue(r.history.eq(0).all())
        self.assertTrue(d.G.eq(r.team).all())

    def test_no_mixed_book_and_season(self):
        for key, value in [("book", "ESPN BET"), ("season", 2025)]:
            d = fixture()
            d.loc[0,key] = value
            with self.assertRaises(ValueError):
                replay(d)

    def test_flat_policy(self):
        m = score(fixture())
        self.assertAlmostEqual(m["acc"], 2/3)
        self.assertEqual(m["balanced"], .75)
        self.assertEqual(m["all_favorable"], .5)
        self.assertEqual(m["fixes_v3"], 1)
        self.assertEqual(m["breaks_v3"], 1)
        self.assertTrue(np.isnan(score(fixture().iloc[-1:])["acc"]))

    def test_composition_sums(self):
        a = fixture().assign(open_total=150.5, close_total=152.5,
                             is_close_field=True, move_actual=[1,-2,3,-4])
        b = a.assign(season=2026, team=[1,-1,1,-1])
        _, table = composition(pd.concat([a, b], ignore_index=True), draws=5)
        total, within, mix = table.estimate.to_list()
        self.assertAlmostEqual(total, within + mix)
        self.assertEqual(mix, 0)
        self.assertEqual(within, .5)


if __name__ == "__main__":
    unittest.main()
