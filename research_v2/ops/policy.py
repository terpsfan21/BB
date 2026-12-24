"""Fixed paper protocol. No broker, stake sizing, notifications or external calls."""
import numpy as np
import pandas as pd
from scipy.special import expit
from ..estimator import score
from .inputs import utc

START = utc("2027-01-01T05:00:00Z")
UNBLIND = utc("2027-04-15T05:00:00Z")


def payout(price):
    if not (100<=abs(price)<=300):
        raise ValueError("Invalid American price")
    return price/100 if price>0 else 100/abs(price)


def risk(model, forecast, row):
    """Compute hypothetical EV per unit. Draws are refunded. No live capital allocation."""
    out = dict(paper_side="PASS", stake=0)
    u = model.get("uncertainty",{}).get("open",{})
    required = ["q05","q95","q10","q90","integer_push","calibration_cov"]
    if not all(k in u for k in required):
        return {**out,"reason":"NO_UNCERTAINTY"}
    opener, line = float(row.open_total), float(row.total)
    # This is a sensitivity calculation at a different strike. It does not condition on
    # information that caused the move. The paper rule abstains on changed lines.
    cal = model["open_cal"]
    adjusted = float(forecast.predicted_total-line)
    logit = float(cal["intercept"]+cal["slope"]*adjusted)
    vec = np.array([1., adjusted])
    var = float(vec@np.asarray(u["calibration_cov"])@vec)
    if not np.isfinite(var) or var < -1e-10:
        raise ValueError("Invalid calibration covariance")
    width = 1.96*np.sqrt(max(0.,var))
    p,lo,hi = expit([logit,logit-width,logit+width])
    push = float(u["integer_push"]) if line.is_integer() else 0.
    if not (0<=push<1 and 0<p<1):
        raise ValueError("Invalid probabilities")
    out.update(pi80=[forecast.predicted_total+u[k] for k in ("q10","q90")],
               pi90=[forecast.predicted_total+u[k] for k in ("q05","q95")],
               p_over_no_push=float(p), p_under_no_push=float(1-p), p_push=push,
               p_over=float((1-push)*p), p_under=float((1-push)*(1-p)),
               calibration_only_95=[float(lo),float(hi)],
               entry_is_opener=opener==line, entry_minus_opener=line-opener,
               # Forecast disagreement across two different reference lines.
               sign_conflict=bool((forecast.close_p-.5)*(forecast.open_p-.5)<0))
    for name,prob,low,odds in [("over",p,lo,row.over_odds),("under",1-p,1-hi,row.under_odds)]:
        pay = payout(odds)
        be = 1/(1+pay)
        out["fair_decimal_"+name] = float(1/prob)
        out["edge_"+name] = float(prob-be)
        out["ev_"+name] = float((1-push)*(prob*(1+pay)-1))
        out["edge_low_"+name] = float(low-be)
    side = "over" if out["ev_over"]>=out["ev_under"] else "under"
    if line!=opener:
        out["reason"]="MOVED_LINE_SENSITIVITY_ONLY"
    elif row.min_boxes<3:
        out["reason"]="LIMITED_HISTORY"
    elif out["edge_"+side]<.01:
        out["reason"]="INSUFFICIENT_PRICE_EDGE"
    elif out["edge_low_"+side]<=0:
        out["reason"]="CALIBRATION_UNCERTAIN"
    else:
        out.update(paper_side=side.upper(),reason="SHADOW_ONLY")
    return out


def reject(row, now, received):
    if not row.ratings_ok:
        return "BAD_RATINGS"
    if pd.isna(row.obs) or row.obs<received:
        return "WAITING_FOR_QUOTE"
    if row.obs>now or now>=row.tip or row.obs>=row.tip:
        return "BAD_TIMING"
    if now-row.obs>pd.Timedelta(minutes=15):
        return "OLD_OBSERVATION"
    if pd.notna(row.book_last_update):
        stamp = utc(row.book_last_update)
        if stamp>row.obs or now-stamp>pd.Timedelta(minutes=15):
            return "STALE_BOOK"
    for l in (row.open_total,row.total):
        if not (80<=l<=250 and float(2*l).is_integer()):
            return "INVALID_TOTAL"
    try:
        vig = sum(1/(1+payout(v)) for v in [row.over_odds,row.under_odds])-1
        if not (0<=vig<=.12):
            return "INVALID_OVERROUND"
    except ValueError:
        return "INVALID_PRICE"
    return None


def evaluate(p,x,model,now,received):
    rows=[]
    for i,row in p.iterrows():
        rec = dict(event=row.espn_id, matchup=row.muid, tip=row.tip.isoformat(),
                   forecast_time=now.isoformat(), schedule_at=row.run.isoformat(),
                   observed_at=None if pd.isna(row.obs) else row.obs.isoformat(),
                   min_boxes=int(row.min_boxes), paper_side="PASS", stake=0)
        reason = reject(row,now,received)
        if reason:
            rows.append({**rec,"reason":reason,"scored":False})
            continue
        pred = score(model,x.loc[[i]],float(row.open_total)).iloc[0]
        rec.update(scored=True, open_total=float(row.open_total), line=float(row.total),
                   over_odds=float(row.over_odds), under_odds=float(row.under_odds),
                   features=x.loc[i].to_dict(), **pred.to_dict())
        rec.update(risk(model,pred,row))
        rows.append(rec)
    return rows

