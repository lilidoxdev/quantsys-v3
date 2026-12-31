"""QuantSys V3 - bot de PAPER trading (argent fictif) sur les perpetuels USDT d'OKX.

N'utilise que des donnees publiques : aucune cle API, aucun wallet, aucune fonction d'ordre reel.
Chaque passage : funding -> valorisation -> au plus un reequilibrage par jour UTC -> rapport.
Un passage manque n'est jamais rattrape : on applique le signal du jour aux prix du moment.
"""
import csv
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

import core

CAPITAL = 10_000.0
FEE = 5e-4             # frais preneur OKX
SLIP = 5e-4            # en plus du prix bid/ask reel
BAND = 0.0025          # ecart minimal (fraction du capital) pour ajuster une position
MAX_HALF_SPREAD = 5e-3  # pas d'ouverture sur un marche trop large
PREFILTER_VOL = 1.5e6
MAX_DD = 0.25          # coupe-circuit : tout fermer et s'arreter
DELIST_PENALTY = 0.01
MIN_UNIVERSE = 20
STABLES = {"USDC", "DAI", "TUSD", "FDUSD", "USDE", "USD1", "USDP", "PYUSD", "EUR", "GBP"}
API = "https://www.okx.com/api/v5/"
DAY = 86_400_000


class DataError(RuntimeError):
    """Donnees de marche incompletes : on ne touche a rien."""


# ---------------------------------------------------------------- donnees OKX
class Okx:
    def __init__(self):
        self.s = requests.Session()
        self.s.mount("https://", requests.adapters.HTTPAdapter(pool_maxsize=8))

    def get(self, path, **q):
        err = None
        for i in range(6):
            try:
                r = self.s.get(API + path, params=q, timeout=20)
                j = r.json()
                if r.status_code == 200 and j.get("code") == "0":
                    return j["data"]
                err = f"HTTP {r.status_code} code {j.get('code')} {j.get('msg')}"
            except (requests.RequestException, ValueError) as e:
                err = repr(e)
            time.sleep(1 + i)
        raise DataError(f"{path} {q}: {err}")

    def market(self):
        """{instId: dict(bid, ask, mid = prix de reference OKX, vol, lot)} pour les perpetuels USDT ouverts."""
        listed = self.get("public/instruments", instType="SWAP")
        marks = {x["instId"]: float(x["markPx"]) for x in self.get("public/mark-price", instType="SWAP") if x["markPx"]}
        inst = {x["instId"]: x for x in listed if x["settleCcy"] == "USDT" and x["ctType"] == "linear" and x["state"] == "live"}
        leaving = self.leaving()
        out = {}
        for t in self.get("market/tickers", instType="SWAP"):
            x = inst.get(t["instId"])
            if not x or not t["bidPx"] or not t["askPx"]:
                continue
            bid, ask, last = float(t["bidPx"]), float(t["askPx"]), float(t["last"] or 0)
            mark = marks.get(t["instId"], 0)
            if not 0 < bid <= ask or not mark or abs((bid + ask) / 2 / mark - 1) > 0.05:
                continue                              # carnet vide ou aberrant
            unit = float(x["ctVal"]) * float(x["ctMult"] or 1)
            out[t["instId"]] = dict(bid=bid, ask=ask, mid=mark,
                                    vol=float(t["volCcy24h"] or 0) * last, lot=float(x["lotSz"]) * unit,
                                    leaving=bool(x.get("expTime")) or t["instId"] in leaving)
        if len(out) < 100 or "BTC-USDT-SWAP" not in out:
            raise DataError(f"marche OKX incomplet ({len(out)} contrats)")
        return out, {x["instId"] for x in listed}      # suspendu != retire

    def leaving(self):
        """Contrats dont OKX a annonce le retrait depuis moins de 21 jours."""
        try:
            pages = self.get("support/announcements", annType="announcements-delistings", page=1)
            recent = [a["title"] for p in pages for a in p["details"]
                      if int(a["pTime"]) > (time.time() - 21 * 86400) * 1000]
        except (DataError, KeyError, ValueError) as e:  # info d'appoint : ne bloque pas le passage
            print("annonces de retrait indisponibles :", e)
            return set()
        return {f"{c}-USDT-SWAP" for t in recent if "delist" in t.lower() and "perpetual" in t.lower()
                for c in re.findall(r"\b([A-Z0-9]+?)USDT\b", t)}

    def notice(self, inst):
        """True si la page d'annonce de retrait du contrat date de moins de 21 jours, None si illisible.

        Verifie en plus du flux d'annonces, qui avait omis INIT le 28/12/2026.
        """
        url = f"https://www.okx.com/help/okx-to-delist-perpetual-futures-for-{inst.split('-')[0].lower()}usdt"
        try:
            r = self.s.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
        except requests.RequestException:
            return None
        if r.status_code == 404:
            return False
        d = re.search(r'"datePublished":"(\d{4}-\d\d-\d\d)', r.text) if r.status_code == 200 else None
        if not d:
            return None
        t = datetime.strptime(d[1], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
        return time.time() - t < 21 * 86400

    def notices(self, insts):
        with ThreadPoolExecutor(4) as ex:
            res = dict(zip(insts, ex.map(self.notice, insts)))
        unknown = sum(v is None for v in res.values())
        if unknown:
            print(f"annonces de retrait illisibles pour {unknown} contrats sur {len(res)}")
        return {i for i, v in res.items() if v}

    def candles(self, inst):
        rows = self.get("market/candles", instId=inst, bar="1Dutc", limit=300)
        time.sleep(0.25)
        return [(int(r[0]) + DAY, float(r[4]), float(r[7])) for r in rows if r[8] == "1"]

    def history(self, insts):
        """Clotures et volumes journaliers ; l'index est l'instant ou la bougie est connue."""
        with ThreadPoolExecutor(5) as ex:
            res = dict(zip(insts, ex.map(self.candles, insts)))
        rows = [(i, *r) for i, l in res.items() for r in l]
        d = pd.DataFrame(rows, columns=["s", "t", "c", "q"])
        C, Q = (d.pivot(index="t", columns="s", values=v).sort_index() for v in "cq")
        return C, Q

    def funding(self, inst, since, until):
        """(somme des taux, date du dernier) regles dans ]since, until]."""
        rows = self.get("public/funding-rate-history", instId=inst, limit=100)
        l = [(int(r["fundingTime"]), float(r["realizedRate"] or r["fundingRate"])) for r in rows]
        l = [x for x in l if since < x[0] <= until]
        return sum(x[1] for x in l), max((x[0] for x in l), default=since)


# ---------------------------------------------------------------- portefeuille
def new_state(now):
    return dict(cash=CAPITAL, positions={}, peak=CAPITAL, start=now, last_run=now, last_signal=0,
                halted=False, dd_alert=False, fees=0.0, funding=0.0, realized=0.0, n_trades=0, btc0=None)


def equity(st):
    return st["cash"] + sum(p["qty"] * (p["mark"] - p["entry"]) for p in st["positions"].values())


def fill(st, inst, dq, px, now, why, trades, fee=FEE):
    """Applique une execution simulee de dq (signe) au prix px."""
    p = st["positions"].get(inst) or dict(qty=0.0, entry=px, mark=px, opened=now, funded=now)
    q0, q1, pnl = p["qty"], p["qty"] + dq, 0.0
    if q0 * dq < 0:                                   # reduction, fermeture ou inversion
        closed = min(abs(dq), abs(q0)) * (1 if q0 > 0 else -1)
        pnl = closed * (px - p["entry"])
        if q1 * q0 < 0:
            p["entry"], p["opened"], p["funded"] = px, now, now
    elif q1:                                          # ouverture ou renforcement
        p["entry"] = (abs(q0) * p["entry"] + abs(dq) * px) / abs(q1)
    cost = abs(dq) * px * fee
    st["cash"] += pnl - cost
    st["fees"] += cost
    st["realized"] += pnl
    st["n_trades"] += 1
    if abs(q1) * px < 1e-6:
        st["positions"].pop(inst, None)
    else:
        p["qty"], p["mark"] = q1, px
        st["positions"][inst] = p
    trades.append(dict(time=iso(now), inst=inst, side="achat" if dq > 0 else "vente", qty=dq,
                       price=px, notional=abs(dq) * px, fee=cost, pnl=pnl, why=why))


def price(m, dq):
    return m["ask"] * (1 + SLIP) if dq > 0 else m["bid"] * (1 - SLIP)


def rebalance(st, w, mk, now, trades):
    """Amene le portefeuille vers les poids w (fraction du capital, signes)."""
    eq = equity(st)
    for inst in sorted(set(w) | set(st["positions"])):
        m = mk.get(inst)
        if not m:
            continue
        cur = st["positions"].get(inst, {}).get("qty", 0.0)
        tgt = round(w.get(inst, 0.0) * eq / m["mid"] / m["lot"]) * m["lot"]
        dq = tgt - cur
        if dq == 0 or (tgt != 0 and abs(dq) * m["mid"] < BAND * eq):
            continue
        reducing = abs(tgt) < abs(cur) and tgt * cur >= 0
        if not reducing and (m["ask"] / m["bid"] - 1) / 2 > MAX_HALF_SPREAD:
            if tgt * cur >= 0:
                continue
            dq = -cur                                 # inversion : on ferme au moins
        fill(st, inst, dq, price(m, dq), now, "reequilibrage", trades)


def step(st, ex, now, log=print):
    """Un passage complet. Modifie st et renvoie les transactions."""
    trades = []
    mk, live = ex.market()
    if st["btc0"] is None:
        st["btc0"] = mk["BTC-USDT-SWAP"]["mid"]
    st["btc"] = mk["BTC-USDT-SWAP"]["mid"]
    for inst, p in list(st["positions"].items()):
        if inst in mk:
            rate, p["funded"] = ex.funding(inst, p["funded"], now)
            f = rate * p["qty"] * mk[inst]["mid"]
            st["cash"] -= f
            st["funding"] -= f
            p["mark"] = mk[inst]["mid"]
        elif inst not in live:                        # contrat retire de la cote
            px = p["mark"] * (1 - DELIST_PENALTY if p["qty"] > 0 else 1 + DELIST_PENALTY)
            fill(st, inst, -p["qty"], px, now, "contrat retire", trades)
        if inst in mk and mk[inst].get("leaving"):    # retrait annonce : sortir avant
            fill(st, inst, -p["qty"], price(mk[inst], -p["qty"]), now, "retrait annonce", trades)
    st["last_run"] = now
    eq = equity(st)
    st["peak"] = max(st["peak"], eq)
    below = eq < st["peak"] * (1 - MAX_DD)
    if not st["halted"] and below and st["dd_alert"]:  # confirme sur deux passages de suite
        st["halted"] = True
        log("COUPE-CIRCUIT : perte maximale atteinte, fermeture de tout")
    st["dd_alert"] = below
    today = now // DAY * DAY
    if st["halted"]:
        for inst, p in list(st["positions"].items()):
            if inst in mk:
                fill(st, inst, -p["qty"], price(mk[inst], -p["qty"]), now, "coupe-circuit", trades)
    elif st["last_signal"] < today:
        cand = sorted(i for i, m in mk.items() if i.split("-")[0] not in STABLES and not m.get("leaving")
                      and (m["vol"] > PREFILTER_VOL or i in st["positions"]))
        C, Q = ex.history(cand)
        held = ["BTC-USDT-SWAP"] + ([i for i in st["positions"] if i in mk] if now - today < DAY / 2 else [])
        if today not in C.index or C.reindex(columns=held).loc[today].isna().any():
            log("bougie du jour pas encore publiee, reessai au prochain passage")
        else:
            C, Q = C.loc[:today], Q.loc[:today]
            u, _ = core.universe(C, Q, core.P)
            n = int(u.iloc[-1].sum())
            if n < MIN_UNIVERSE:
                raise DataError(f"univers trop petit ({n})")
            w = core.targets(C, Q, last=1).iloc[-1]
            w = w[w != 0].to_dict()
            for inst in ex.notices(sorted(set(w) | set(st["positions"]))):
                log("retrait annonce, contrat ecarte :", inst)
                w.pop(inst, None)
            rebalance(st, w, mk, now, trades)
            st["last_signal"], st["universe"] = today, n
            log(f"signal du jour : {n} marches, {len(trades)} transactions")
    for inst, p in st["positions"].items():
        if inst in mk:
            p["mark"] = mk[inst]["mid"]
    st["peak"] = max(st["peak"], equity(st))
    return trades


# ---------------------------------------------------------------- fichiers et rapport
def iso(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M")


def append(path, rows):
    if not rows:
        return
    new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, rows[0].keys())
        if new:
            w.writeheader()
        w.writerows(rows)


def svg(hist, W=900, H=300):
    if len(hist) < 2:
        return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}"/>'
    e = [100 * (float(h["equity"]) / CAPITAL - 1) for h in hist]
    b = [100 * (float(h["btc"]) / float(hist[0]["btc"]) - 1) for h in hist]
    t = [datetime.strptime(h["time"], "%Y-%m-%d %H:%M").timestamp() for h in hist]
    lo, hi = min(e + b + [0]), max(e + b + [0])
    k = (H - 60) / ((hi - lo) or 1)
    X = lambda v: 60 + (W - 80) * (v - t[0]) / ((t[-1] - t[0]) or 1)
    Y = lambda v: 40 + (hi - v) * k
    line = lambda s, c: (f'<polyline fill="none" stroke="{c}" stroke-width="2" points="'
                         + " ".join(f"{X(a):.1f},{Y(v):.1f}" for a, v in zip(t, s)) + '"/>')
    txt = lambda x, y, s, c="#666": f'<text x="{x}" y="{y}" font-family="sans-serif" font-size="13" fill="{c}">{s}</text>'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}"><rect width="{W}" height="{H}" fill="#fff"/>'
            f'<line x1="60" x2="{W - 20}" y1="{Y(0):.1f}" y2="{Y(0):.1f}" stroke="#ccc"/>' + txt(8, Y(0) + 4, "0 %")
            + txt(8, 44, f"{hi:+.1f} %") + txt(8, H - 16, f"{lo:+.1f} %") + line(b, "#e08a00") + line(e, "#1f6feb")
            + txt(60, 20, f"Bot {e[-1]:+.2f} %", "#1f6feb") + txt(200, 20, f"Bitcoin {b[-1]:+.2f} %", "#b36b00") + "</svg>")


def report(st):
    eq = equity(st)
    ps = sorted(st["positions"].items(), key=lambda x: -abs(x[1]["qty"] * x[1]["mark"]))
    val = {i: p["qty"] * p["mark"] for i, p in ps}
    L, S = sum(v for v in val.values() if v > 0), -sum(v for v in val.values() if v < 0)
    o = ["# QuantSys V3 : paper trading (argent fictif)", "",
         f"Mis a jour : **{iso(st['last_run'])} UTC**. Etat : **{'ARRETE (coupe-circuit)' if st['halted'] else 'actif'}**", "",
         "| | |", "|---|---|",
         f"| Capital | **{eq:,.2f} $** (depart {CAPITAL:,.0f} $, {100 * (eq / CAPITAL - 1):+.2f} %) |",
         f"| Bitcoin sur la meme periode | {100 * (st['btc'] / st['btc0'] - 1):+.2f} % |",
         f"| Baisse depuis le plus haut | {100 * (eq / st['peak'] - 1):.2f} % (arret a -{MAX_DD:.0%}) |",
         f"| Achats / ventes a decouvert | {L:,.0f} $ / {S:,.0f} $ |",
         f"| Transactions, frais, funding | {st['n_trades']}, {st['fees']:.2f} $, {st['funding']:+.2f} $ |",
         f"| Dernier signal | {iso(st['last_signal'])[:10] if st['last_signal'] else '-'}, {st.get('universe', 0)} marches suivis |",
         "", "![Evolution](data/equity.svg)", "", "## Positions", "",
         "| Marche | Sens | Valeur | Entree | Prix | Gain latent |", "|---|---|---|---|---|---|"]
    for i, p in ps:
        o.append(f"| {i.split('-')[0]} | {'achat' if p['qty'] > 0 else 'vente'} | {abs(val[i]):,.0f} $ | {p['entry']:.6g} "
                 f"| {p['mark']:.6g} | {p['qty'] * (p['mark'] - p['entry']):+.2f} $ |")
    return "\n".join(o + ["", "Details de la strategie et limites : [STRATEGIE.md](STRATEGIE.md)", ""])


def telegram(text):
    tok, chat = os.environ.get("QUANTSYS_TELEGRAM_BOT_TOKEN"), os.environ.get("QUANTSYS_TELEGRAM_CHAT_ID")
    if not tok or not chat:
        return
    try:
        r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", json=dict(chat_id=chat, text=text), timeout=15)
        if r.status_code != 200:
            print("telegram: HTTP", r.status_code)
    except requests.RequestException as e:
        print("telegram:", type(e).__name__)          # jamais l'URL : elle contient le jeton


def write(path, text):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def main(root=Path(__file__).parent, ex=None, now=None):
    data = root / "data"
    data.mkdir(exist_ok=True)
    now = now or int(time.time() * 1000)
    f = data / "state.json"
    st = json.loads(f.read_text(encoding="utf-8")) if f.exists() else new_state(now)
    was_halted = st["halted"]
    try:
        trades = step(st, ex or Okx(), now)
    except DataError as e:                            # rien n'est ecrit : l'etat precedent reste valable
        print("DONNEES INDISPONIBLES :", e)
        return 1
    eq = equity(st)
    append(data / "trades.csv", trades)
    append(data / "equity.csv", [dict(time=iso(now), equity=round(eq, 2), btc=st["btc"], positions=len(st["positions"]))])
    with open(data / "equity.csv", encoding="utf-8") as h:
        write(data / "equity.svg", svg(list(csv.DictReader(h))))
    write(root / "README.md", report(st))
    write(f, json.dumps(st, indent=1))                # en dernier
    msg = f"[V3] {eq:,.2f} $ ({100 * (eq / CAPITAL - 1):+.2f} %), {len(st['positions'])} positions, {len(trades)} transactions"
    print(msg)
    if trades or st["halted"] != was_halted:
        telegram(("COUPE-CIRCUIT. " if st["halted"] else "") + msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
