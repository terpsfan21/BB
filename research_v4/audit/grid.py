"""Line-format stress on real 2024 data. All counterfactuals are diagnostics only."""
import numpy as np
import pandas as pd
from .fit import DK, OUT, load_data, ridge
from .score import summarize


def run():
    s, z = load_data()
    tr = s.source.eq("mixed")
    te = s.source.eq("explicit") & s.book.eq(DK) & s.season.eq(2024)
    rows = []
    d = s[te].copy()
    # Unchanged controls and deterministic ties. Random ties below use exact averaging.
    def point(x, shift):
        return x + shift * x.mod(1).eq(0)
    for op in [0,-.5,.5]:
        change = point(d.open_total, op)-d.open_total
        a = z[te].copy()
        a["opener"] += change
        a["pace_adjusted_gap"] += change
        a["simple_gap"] -= change
        p = ridge(z[tr].to_numpy(), a.to_numpy(), s.y[tr].to_numpy(), .01)
        for cl in [0,-.5,.5]:
            t = d.assign(open_total=point(d.open_total,op),close_total=point(d.close_total,cl),refit=p,
                         open_over=np.nan, open_under=np.nan)
            t["y"] = t.close_total-t.open_total
            results = summarize(t)
            keep = ["n","changed","correct","flat","acc","balanced","mcc","mae","gain","corr"]
            rows.append(dict(integer_open_shift=op,integer_close_shift=cl,
                             **{k:results[k] for k in keep}))
    df = pd.DataFrame(rows)
    both = df[df.integer_open_shift.ne(0)&df.integer_close_shift.ne(0)]
    print("independent fair ties, expected hits divided by expected changed",
          both.correct.sum()/both.changed.sum())
    df.to_csv(OUT/"grid.csv",index=False)


if __name__ == "__main__":
    run()
