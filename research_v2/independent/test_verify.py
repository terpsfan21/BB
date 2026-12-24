"""Data-independent checks. Run with python -m unittest research_v2.independent.test_verify."""
import unittest
import numpy as np
import pandas as pd
from .verify import match, result


class AuditTests(unittest.TestCase):
    def frames(self):
        # Prior season aliases inferred only via known opponents and dates.
        schedule=[]; archive=[]
        for i in range(4):
            for j,name in enumerate(["A","B"]):
                day=f"2024-01-{i+1:02d}"
                schedule.append((2024,day,name,f"Opponent {i}{j}"))
                archive.append((2024,day,name+" Long",f"Opponent {i}{j}",120))
        schedule.append((2025,"2025-01-01","A","B"))
        archive.append((2025,"2025-01-01","B Long","A Long",175))
        return pd.DataFrame(schedule,columns=["season","date","team1","team2"]), pd.DataFrame(
            archive,columns=["season","date","one","two","final"])

    def test_scores_do_not_drive_match(self):
        g,e=self.frames()
        original=match(g,e,2025)
        self.assertEqual(len(original),1)
        e["final"]=np.nan
        self.assertTrue(original.index.equals(match(g,e,2025).index))

    def test_duplicate_event_abstains(self):
        g,e=self.frames()
        self.assertTrue(match(g,pd.concat([e,e.tail(1)]),2025).empty)

    def test_win_push_loss_pass(self):
        profit=result(pd.Series([140,130,120,130,150]),pd.Series([130]*5),
                      pd.Series([2,2,2,.1,-2]),-110,-120)
        np.testing.assert_allclose(profit,[100/110,0,-1,np.nan,-1],equal_nan=True)


if __name__=="__main__":
    unittest.main()
