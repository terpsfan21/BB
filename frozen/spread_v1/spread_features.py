"""FROZEN spread model v1 feature code.  Do not edit: any change makes it a new model version.

Signed versions (second team minus first team) of the season-to-date rates the frozen totals model
uses.  The rates themselves come from frozen/v1/features.py::style_features; the centring constants
are read from this folder's model.json.
"""
import numpy as np
import pandas as pd

RATES = ["o_3par", "o_3p_pct", "o_2p_pct", "o_ftr", "o_ft_pct", "o_tov", "o_orb", "o_ast",
         "d_3par", "d_3p_pct", "d_ftr", "d_tov", "d_orb", "d_stl", "d_blk", "d_foul"]
CROSSES = (("o_3par", "d_3par"), ("o_tov", "d_tov"), ("o_orb", "d_orb"), ("o_ftr", "d_ftr"))


def spread_features(g, lgm):
    """The 24 model inputs.  `g` needs t?_tm_adjt, t?_s_*, t?_ret_min and t?_new_coach.
    team1 is the visitor (or first-listed team on a neutral floor), team2 the home team."""
    f = pd.DataFrame(index=g.index)
    f["tempo_diff"] = g.t2_tm_adjt - g.t1_tm_adjt
    f["ret_min_diff"] = g.t2_ret_min - g.t1_ret_min
    f["new_coach_diff"] = g.t2_new_coach - g.t1_new_coach
    early = np.exp(-np.minimum(g.t1_s_gp, g.t2_s_gp) / 6.0)
    f["ret_min_diff_x_early"] = f.ret_min_diff * early
    for r in RATES:
        f[r + "_diff"] = g[f"t2_s_{r}"] - g[f"t1_s_{r}"]
    for o, d in CROSSES:
        f[f"x_{o[2:]}"] = ((g[f"t2_s_{o}"] - lgm[o]) * (g[f"t1_s_{d}"] - lgm[d])
                           - (g[f"t1_s_{o}"] - lgm[o]) * (g[f"t2_s_{d}"] - lgm[d]))
    return f
