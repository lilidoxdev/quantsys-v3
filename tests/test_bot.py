import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import bot
import core

D0 = 20_000 * bot.DAY


class Fake:
    def __init__(self, n=40, days=200, seed=1, drift=0.0):
        g = np.random.default_rng(seed)
        self.names = ["BTC-USDT-SWAP"] + [f"C{i}-USDT-SWAP" for i in range(n - 1)]
        r = g.normal(drift, 0.04, (days, n)) + np.linspace(-0.01, 0.01, n)
        idx = [D0 - (days - 1 - i) * bot.DAY for i in range(days)]
        self.C = pd.DataFrame(100 * np.exp(r.cumsum(0)), idx, self.names)
        self.noticed = set()
        self.leave, self.susp, self.gone, self.fund, self.mult, self.calls = set(), set(), set(), 0.0, {}, 0

    def market(self):
        mk = {}
        for s in self.names:
            if s in self.gone | self.susp:
                continue
            p = self.C[s].iloc[-1] * self.mult.get(s, 1)
            mk[s] = dict(bid=p * .9999, ask=p * 1.0001, mid=p, vol=1e8, lot=1e-6, leaving=s in self.leave)
        return mk, set(self.names) - self.gone

    def history(self, insts):
        self.calls += 1
        return self.C[insts], self.C[insts] * 0 + 1e8

    def notices(self, insts):
        return self.noticed & set(insts)

    def funding(self, inst, since, until):
        return self.fund, until


def opened(**k):
    ex, st = Fake(**k), bot.new_state(D0 + 1000)
    return ex, st, bot.step(st, ex, D0 + 3_600_000)


def test_opens_long_and_short_within_limits():
    ex, st, tr = opened()
    w = [p["qty"] * p["mark"] / bot.equity(st) for p in st["positions"].values()]
    assert tr and max(w) > 0 > min(w)
    assert sum(map(abs, w)) <= 1.52
    assert bot.equity(st) == pytest.approx(bot.CAPITAL - sum(t["notional"] for t in tr) * 11e-4, abs=2)


def test_one_rebalance_per_day_and_no_catch_up():
    ex, st, _ = opened()
    n = st["n_trades"]
    assert bot.step(st, ex, D0 + 9_000_000) == [] and ex.calls == 1 and st["n_trades"] == n


def test_missing_candle_retries_later():
    ex, st, _ = opened()
    assert bot.step(st, ex, D0 + bot.DAY + 1000) == [] and st["last_signal"] == D0


def test_accounting_identity():
    st, tr = bot.new_state(0), []
    for dq, px in [(2, 100), (1, 130), (-5, 120), (-1, 90), (3, 80)]:   # renfort, inversion, fermeture
        bot.fill(st, "X", dq, px, 0, "t", tr)
    assert not st["positions"]
    flow = sum(-t["qty"] * t["price"] - t["fee"] for t in tr)
    assert bot.equity(st) == pytest.approx(bot.CAPITAL + flow)
    assert st["realized"] - st["fees"] == pytest.approx(flow)


def test_funding_sign():
    ex, st, _ = opened()
    net = sum(p["qty"] * p["mark"] for p in st["positions"].values())
    e = bot.equity(st); ex.fund = 0.001
    bot.step(st, ex, D0 + 9_000_000)
    assert bot.equity(st) - e == pytest.approx(-0.001 * net)


def test_kill_switch_closes_everything_and_stays_off():
    ex, st, _ = opened()
    for s, p in st["positions"].items():
        ex.mult[s] = 0.4 if p["qty"] > 0 else 1.9
    bot.step(st, ex, D0 + 9_000_000)
    assert not st["halted"]                       # un seul passage ne suffit pas
    bot.step(st, ex, D0 + 9_500_000)
    assert st["halted"] and not st["positions"]
    assert bot.step(st, ex, D0 + 10_000_000) == []


def test_delisted_is_closed():
    ex, st, _ = opened()
    s = next(i for i in st["positions"] if i != "BTC-USDT-SWAP"); ex.gone.add(s)
    tr = bot.step(st, ex, D0 + 9_000_000)
    assert s not in st["positions"] and tr[0]["why"] == "contrat retire"


def test_no_lookahead():
    ex = Fake(); Q = ex.C * 0 + 1e8
    full = core.targets(ex.C, Q, last=30)
    cut = core.targets(ex.C.iloc[:-10], Q.iloc[:-10], last=1)
    pd.testing.assert_series_equal(full.iloc[-11], cut.iloc[-1])


def test_data_error_writes_nothing_and_files_written(tmp_path):
    ex = Fake()
    assert bot.main(tmp_path, ex, D0 + 1000) == 0
    before = (tmp_path / "data/state.json").read_text()
    assert json.loads(before)["positions"] and "Positions" in (tmp_path / "README.md").read_text(encoding="utf-8")
    def boom(): raise bot.DataError("x")
    ex.market = boom
    assert bot.main(tmp_path, ex, D0 + 9_000_000) == 1
    assert (tmp_path / "data/state.json").read_text() == before


def test_suspended_is_kept():
    ex, st, _ = opened()
    s = next(i for i in st["positions"] if i != "BTC-USDT-SWAP"); ex.susp.add(s)
    assert bot.step(st, ex, D0 + 9_000_000) == [] and s in st["positions"]


def test_wide_spread_flip_only_closes():
    st, tr = bot.new_state(0), []
    bot.fill(st, "X", 10, 100, 0, "t", tr)
    bot.rebalance(st, {"X": -0.1}, {"X": dict(bid=98, ask=102, mid=100, lot=1e-6)}, 0, tr)
    assert "X" not in st["positions"]


def test_announced_delisting_is_sold_and_not_rebought():
    ex, st, _ = opened()
    s = next(i for i in st["positions"] if i != "BTC-USDT-SWAP"); ex.leave.add(s)
    tr = bot.step(st, ex, D0 + 9_000_000)
    assert s not in st["positions"] and [t["why"] for t in tr] == ["retrait annonce"]
    st["last_signal"] = 0
    bot.step(st, ex, D0 + 9_500_000)
    assert s not in st["positions"] and st["positions"]


def test_delisting_titles(monkeypatch):
    now = str(int(bot.time.time() * 1000))
    d = [dict(title=t, pTime=p) for t, p in [("OKX to delist perpetual futures for INITUSDT", now),
         ("OKX to delist perpetual futures for AAUSDT, BBUSDT and CCUSDT", now), ("OKX to delist X spot trading pairs", now),
         ("OKX to delist perpetual futures for OLDUSDT", "1")]]
    ex = bot.Okx(); monkeypatch.setattr(ex, "get", lambda *a, **k: [dict(details=d)])
    assert ex.leaving() == {f"{c}-USDT-SWAP" for c in ("INIT", "AA", "BB", "CC")}


def test_notice_page_excludes_contract():
    ex, st, _ = opened()
    s = next(i for i in st["positions"] if i != "BTC-USDT-SWAP"); ex.noticed.add(s)
    st["last_signal"] = 0
    bot.step(st, ex, D0 + 9_500_000)
    assert s not in st["positions"] and st["positions"]
