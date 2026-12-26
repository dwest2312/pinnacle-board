"""College football season facts for teams on the board: plain box score averages, no projection is made here."""
import json, os, sys
import pandas as pd
ST = ["py", "pa", "pc", "ruy", "ra", "ry", "rec"]   # passing yards, attempts, completions, rushing yards, attempts, receiving yards, receptions
FOOT = {"UL Lafayette": "UL - Lafayette", "UL Monroe": "UL - Monroe", "UTSA": "Texas San Antonio", "Kennesaw State": "Kennesaw St", "Charlotte": "Charlotte U", "Sam Houston": "Sam Houston State", "Southern Mississippi": "Southern Miss", "UConn": "Connecticut"}

def box(path):
    d = pd.read_parquet(path); d = d[d.category.isin(["passing", "rushing", "receiving"]) & d.athlete_id.notna()]; n = lambda k: pd.to_numeric(d[k], errors="coerce")
    ca = d["completions/passingAttempts"].astype("string").str.split("/", expand=True)
    d = d.assign(py=n("passingYards"), pa=pd.to_numeric(ca[1], errors="coerce"), pc=pd.to_numeric(ca[0], errors="coerce"), ruy=n("rushingYards"), ra=n("rushingAttempts"), ry=n("receivingYards"), rec=n("receptions"))
    g = d.groupby(["game_id", "team_id", "athlete_id"]); x = g[ST].max().astype(float).fillna(0); x["name"] = g.athlete_name.first(); x = x.reset_index()
    x = x[~x.name.astype(str).str.strip(" -").str.upper().isin(["TEAM", ""])]
    for c in ("game_id", "team_id", "athlete_id"): x[c] = x[c].astype("int64")
    return x

def players(boxes, sched, teams, board, now):
    pin = {int(i): n for i, n in teams.items()}; ids = {n: i for i, n in pin.items()}; x = box(boxes)
    s = pd.read_csv(sched, low_memory=False); s = s[s.home_points.notna()]; s["d"] = pd.to_datetime(s.start_date, utc=True)
    h = s[["game_id", "d", "home_id", "away_id", "home_points", "home_division", "away_team"]].set_axis(["game_id", "d", "team_id", "opp", "pf", "div", "on"], axis=1)
    w = s[["game_id", "d", "away_id", "home_id", "away_points", "away_division", "home_team"]].set_axis(["game_id", "d", "team_id", "opp", "pf", "div", "on"], axis=1)
    g = pd.concat([h, w], ignore_index=True); x = x.merge(g, on=["game_id", "team_id"]).sort_values("d")
    t = x.groupby(["game_id", "team_id", "opp", "d", "pf", "div"])[ST].sum().reset_index().sort_values("d"); al = t.groupby("opp")[ST].mean(); fbs = set(t[t["div"] == "fbs"].team_id); rk = al[al.index.isin(fbs)].rank(ascending=False)
    r = lambda v, k=2: round(float(v), k); T = {}
    for b in board:
        if b.get("league") != "CFB": continue
        for nm in (b["away"], b["home"]):
            nm = FOOT.get(nm, nm); i = ids.get(nm); q = t[t.team_id == i]
            if i is None or len(q) < 4 or i not in al.index or i not in rk.index: continue
            late, L = set(q.game_id.tail(2)), []
            for a, p in x[x.team_id == i].groupby("athlete_id"):
                m = p[ST].mean()
                if len(p) < 3 or not (m.pa >= 8 or m.ra >= 4 or m.rec >= 1.2): continue
                e = p[ST].ewm(halflife=2, min_periods=1).mean().iloc[-1]
                L.append([str(p["name"].iloc[-1]), len(p), [r(m[k]) for k in ST], [r(e[k]) for k in ST], int(not late & set(p.game_id)), [[f"{v.d:%Y-%m-%d}", str(v.on), *(int(getattr(v, k)) for k in ST)] for v in p.tail(6)[::-1].itertuples()]])
            T[nm] = {"pf": r(q.pf.mean()), "n": len(q), "al": [r(al.loc[i, k]) for k in ST], "rk": [int(rk.loc[i, k]) for k in ST], "p": sorted(L, key=lambda z: -(z[3][1] * 2 + z[3][4] + z[3][6] * 2))}
    return {"at": now.strftime("%Y-%m-%dT%H:%MZ"), "through": f"{t.d.max():%Y-%m-%d}", "of": len(rk), "teams": T}
