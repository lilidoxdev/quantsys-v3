"""QuantSys V3 : poids cibles a partir de clotures et volumes journaliers.

Le backtest et le bot appellent la meme fonction : aucune divergence possible.
Deux moteurs, a parts egales, sur les contrats perpetuels les plus liquides :
  - tendance : achat de ce qui monte, vente a decouvert de ce qui baisse (10/20/40/80 j) ;
  - force relative : achat des 20 % les plus forts, vente des 20 % les plus faibles (7/14/30 j).
"""
import numpy as np
import pandas as pd

P = dict(top_n=60, min_quote_vol=5e6, min_age=60, min_vol=0.005, cap=0.10, smooth=5,
         target_vol=0.15, max_scale=2.0, max_gross=1.5, min_names=15, quantile=0.2)
MIN_DAYS = 100  # jours d'historique necessaires au bot


def universe(C, Q, p):
    vol = C.pct_change(fill_method=None).rolling(30, min_periods=20).std()
    qv = Q.rolling(30, min_periods=20).median()
    ok = (C.notna().cumsum() >= p["min_age"]) & (qv > p["min_quote_vol"]) & C.notna() & (vol > p["min_vol"])
    return ok & (qv.where(ok).rank(axis=1, ascending=False) <= p["top_n"]), vol


def trend(C, u, vol, p):
    s = sum(np.sign(C / C.shift(n) - 1) for n in (10, 20, 40, 80)) / 4
    iv = (1 / vol).where(u)
    return (iv.div(iv.sum(axis=1), axis=0) * s).fillna(0).clip(-p["cap"], p["cap"])


def relative(C, u, vol, p):
    s = sum((C / C.shift(n) - 1).div(vol * n ** .5).where(u).rank(axis=1, pct=True) for n in (7, 14, 30))
    k = s.rank(axis=1, pct=True)
    iv = 1 / vol
    L, S = iv.where(k > 1 - p["quantile"]), iv.where(k <= p["quantile"])
    L, S = L.div(L.sum(axis=1), axis=0) / 2, S.div(S.sum(axis=1), axis=0) / 2
    w = L.fillna(0).clip(upper=p["cap"]) - S.fillna(0).clip(upper=p["cap"])
    return w.where(s.notna().sum(axis=1) >= p["min_names"], 0)


def targets(C, Q, p=None, last=None):
    """Poids signes par jour (fraction du capital). last=n : seulement les n derniers jours."""
    p = {**P, **(p or {})}
    u, vol = universe(C, Q, p)
    raw = (trend(C, u, vol, p) + relative(C, u, vol, p)) / 2
    w = raw.rolling(p["smooth"], min_periods=1).mean()
    r = C.pct_change(fill_method=None).fillna(0)
    if last:
        w = w.iloc[-last:]
    out = w * 0.0
    for d in w.index:
        x = w.loc[d]; x = x[x != 0]
        if x.empty:
            continue
        v = (r.loc[:d, x.index].iloc[-40:] @ x).std() * 365 ** .5
        x = x * (min(p["target_vol"] / v, p["max_scale"]) if v > 0 else 0)
        g = x.abs().sum()
        out.loc[d, x.index] = x * min(1, p["max_gross"] / g) if g else 0
    return out
