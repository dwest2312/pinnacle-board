"""College basketball score projections from free box scores: points per possession and pace, adjusted for opponent and home court,
started from last season and pulled toward it early. Hot or cold three-point shooting is pulled back.
Settings were chosen on 2024-25 and 2025-26. Tested once on 502 December 2026 games: average miss 9.8 on margins (Pinnacle's close 9.4) and 13.7 on totals (13.6)."""
import json, os
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))


def box(c, y):
    b = pd.read_parquet(f"{c}/team_box_{y}.parquet"); n = lambda k: pd.to_numeric(b[k], errors="coerce")
    b["poss"] = n("field_goals_attempted") - n("offensive_rebounds") + n("total_turnovers").fillna(n("turnovers")) + .475 * n("free_throws_attempted")
    b["pts"] = n("team_score"); b["d"] = pd.to_datetime(b.game_date); b["x3"] = n("three_point_field_goals_attempted"); b["m3"] = n("three_point_field_goals_made")
    g = b.merge(b[["game_id", "team_id", "poss"]].rename(columns={"team_id": "opponent_team_id", "poss": "op"}), on=["game_id", "opponent_team_id"]); g["poss"] = (g.poss + g.op) / 2
    s = pd.read_parquet(f"{c}/mbb_schedule_{y}.parquet"); s["game_id"] = s["id"]; g = g.merge(s[["game_id", "neutral_site"]], on="game_id", how="left")
    g["hf"] = np.where(g.neutral_site == True, 0, np.where(g.team_home_away == "home", 1, -1)); g["eff"] = 100 * g.pts / g.poss
    return g[(g.poss > 45) & (g.poss < 105) & g.eff.notna() & g.x3.notna()]


class Ratings:
    def __init__(s, g, prior=None, k=5., kt=4., w=.75, luck=.5):
        T = sorted(set(g.team_id) | set(g.opponent_team_id)); ix = {t: i for i, t in enumerate(T)}; n, m = len(T), len(g); a, b = g.team_id.map(ix).values, g.opponent_team_id.map(ix).values
        s.mu, s.t = g.eff.mean(), g.poss.mean(); last = lambda j: np.array([0. if prior is None else w * prior.get(t, (0, 0, 0))[j] for t in T])
        y = (g.eff + 300 * luck * (g.x3 * g.m3.sum() / g.x3.sum() - g.m3) / g.poss).values - s.mu
        X = np.zeros((m, 2 * n + 1)); X[np.arange(m), a] = 1; X[np.arange(m), n + b] = 1; X[:, 2 * n] = g.hf.values; off = np.r_[last(0), last(1), 0]
        c = np.linalg.solve(X.T @ X + np.diag(np.r_[np.full(2 * n, k), 1e-3]), X.T @ (y - X @ off)) + off; s.o, s.d, s.h = dict(zip(T, c[:n])), dict(zip(T, c[n:2 * n])), c[2 * n]
        Z = np.zeros((m, n)); Z[np.arange(m), a] = 1; Z[np.arange(m), b] += 1; q0 = last(2); s.q = dict(zip(T, np.linalg.solve(Z.T @ Z + np.eye(n) * kt * 2, Z.T @ (g.poss.values - s.t - Z @ q0)) + q0))

    def prior(s): return {t: (s.o[t], s.d[t], s.q[t]) for t in s.o}

    def pred(s, A, H, neutral):
        f = lambda d, t: d.get(t, 0); p = s.t + f(s.q, A) + f(s.q, H); h = 0 if neutral else s.h
        return (s.mu + f(s.o, A) + f(s.d, H) - h) * p / 100, (s.mu + f(s.o, H) + f(s.d, A) + h) * p / 100


def build(c, y, state, old, now):
    """c: folder with the box scores, state: the saved Pinnacle board, old: this league's last output"""
    pin = json.load(open(f"{HERE}/teams.json")); s = pd.read_parquet(f"{c}/mbb_schedule_{y}.parquet"); s["t"] = pd.to_datetime(s["date"], utc=True); T = {}
    for a in ("home", "away"):
        for x in s[[a + k for k in ("_id", "_location", "_display_name", "_short_display_name", "_abbreviation", "_color")]].drop_duplicates(a + "_id").itertuples(index=False): T[str(x[0])] = x
    code, teams = {}, {}
    for i, n in pin.items():
        if i not in T: continue
        x = T[i]; k = str(x[4]); k = k if k not in teams else f"{k}{i}"; code[n] = (k, int(i)); teams[k] = [n, x[2], x[3], x[5] if isinstance(x[5], str) else ""]
    last, cur = box(c, y - 1), box(c, y); cur = cur[cur.d < now.tz_convert("America/New_York").tz_localize(None).normalize()]; M = Ratings(cur, Ratings(last, k=.6, luck=.4).prior(), k=1.5, w=1.2, luck=.4); P = Ratings(cur, Ratings(last, k=5, luck=.5).prior())
    first, rows, lost = dict(old.get("first", {})), [], []; done = cur.sort_values("d")
    for gid, g in state["games"].items():
        t = pd.Timestamp(g["start"])
        if g["league"] != "CBB" or t < now - pd.Timedelta(minutes=5) or not {"spread", "total"} & set(g["markets"]): continue
        if g["away"] not in code or g["home"] not in code: lost.append(f"{g['away']} at {g['home']}"); continue
        (ka, a), (kh, h) = code[g["away"]], code[g["home"]]; e = s[(s.t - t).abs() < pd.Timedelta(hours=14)]; e = e[(e.away_id.astype(int).isin([a, h])) & (e.home_id.astype(int).isin([a, h]))]
        neutral = bool(len(e) and e.iloc[0].neutral_site == True); p, q = M.pred(a, h, neutral), P.pred(a, h, neutral); margin, total = 1.05 * (p[1] - p[0]), sum(q); day = t.tz_convert("America/New_York").tz_localize(None).normalize()
        if not (-60 < margin < 60 and 100 < total < 200): lost.append(f"odd number for {g['away']} at {g['home']}"); continue
        n = [int(((done.team_id == z) & (done.d < day)).sum()) for z in (a, h)]; lp = [done[(done.team_id == z) & (done.d < day)].d.max() for z in (a, h)]
        met = done[(done.team_id == a) & (done.opponent_team_id == h)]; met = pd.concat([last[(last.team_id == a) & (last.opponent_team_id == h)], met]).sort_values("d").tail(5)[::-1]
        rows.append({"league": "CBB", "a": ka, "h": kh, "start": t.strftime("%Y-%m-%dT%H:%MZ"), "margin": round(margin, 1), "total": round(total, 1), "missing": [], "flags": ["Neutral court"] if neutral else [],
                     "met": [[f"{r.d:%Y-%m-%d}", ka, int(r.team_score), kh, int(r.opponent_team_score)] for r in met.itertuples()], "rest": [int((day - x).days) if pd.notna(x) else None for x in lp], "n": n})
        if gid not in first: first[gid] = [now.strftime("%Y-%m-%dT%H:%MZ"), round(margin, 1), round(total, 1), -g["markets"]["spread"]["cur"]["line"] if "spread" in g["markets"] else None, g["markets"]["total"]["cur"]["line"] if "total" in g["markets"] else None]
    keep = (now - pd.Timedelta(days=12)).strftime("%Y-%m-%dT%H:%MZ"); first = {k: v for k, v in first.items() if v[0] >= keep}
    if lost: print("college games without a projection:", lost[:20])
    return {"through": f"{cur.d.max():%Y-%m-%d}", "rows": sorted(rows, key=lambda r: r["start"]), "teams": teams, "first": first}


def players(c, y, out, now):
    """Season box score facts for teams that play in the next two days. Plain statistics only: no projection is made here"""
    p = pd.read_parquet(f"{c}/player_box_{y}.parquet"); today = now.tz_convert("America/New_York").tz_localize(None).normalize(); p["d"] = pd.to_datetime(p.game_date)
    for k in ("minutes", "points", "rebounds", "assists"): p[k] = pd.to_numeric(p[k], errors="coerce")
    p = p[(p.minutes.fillna(0) > 0) & (p.d < today)].sort_values(["athlete_id", "d", "game_id"]).drop_duplicates(["athlete_id", "game_id"]); p["starter"] = p.starter.astype(float)
    t = pd.read_parquet(f"{c}/team_box_{y}.parquet"); t["d"] = pd.to_datetime(t.game_date); t = t[t.d < today]; n = lambda k: pd.to_numeric(t[k], errors="coerce"); t["pts"], t["reb"], t["ast"] = n("team_score"), n("total_rebounds"), n("assists")
    t = t.merge(t[["game_id", "team_id", "reb", "ast"]].rename(columns={"team_id": "opponent_team_id", "reb": "oreb", "ast": "oast"}), on=["game_id", "opponent_team_id"])
    soon = (now + pd.Timedelta(hours=48)).strftime("%Y-%m-%dT%H:%MZ"); want = {k for r in out["rows"] if r["start"] <= soon for k in (r["a"], r["h"])}
    ids = {k: next(int(i) for i, n in json.load(open(f"{HERE}/teams.json")).items() if n == out["teams"][k][0]) for k in want}; ab = dict(zip(t.team_id, t.team_abbreviation)); T = {}
    ew = lambda s, h: float(s.ewm(halflife=h, min_periods=1).mean().iloc[-1]); r2 = lambda x, k=2: round(float(x), k)
    for k, i in ids.items():
        g = t[t.team_id == i].sort_values("d")
        if len(g) < 3: continue
        late = set(g.game_id.tail(3)); L = []
        for a, q in p[p.team_id == i].groupby("athlete_id"):
            if len(q) < 3 or q.minutes.mean() < 10: continue
            m, m3 = q.minutes.sum(), ew(q.minutes, 2); rate = [(q[s].sum() + 60 * b) / (m + 60) for s, b in (("points", .4), ("rebounds", .155), ("assists", .065))]; form = [ew(q[s], 3) / max(m3, 4) for s in ("points", "rebounds", "assists")]
            L.append([q.athlete_display_name.iloc[-1], len(q), r2(m / len(q)), r2(m3), r2(ew(q.starter, 2)), *(r2(x, 4) for x in rate), *(r2(x, 4) for x in form), int(not late & set(q.game_id)),
                      [[f"{x.d:%Y-%m-%d}", str(ab.get(x.opponent_team_id, x.opponent_team_abbreviation)), int(x.minutes), int(x.points), int(x.rebounds), int(x.assists)] for x in q.tail(6)[::-1].itertuples()]])
        T[k] = {"s": [r2(g.pts.mean()), r2(g.reb.mean()), r2(g.ast.mean())], "al": [r2(g.oreb.mean()), r2(g.oast.mean())], "p": sorted(L, key=lambda x: -x[3])}
    d1 = {int(i) for i in json.load(open(f"{HERE}/teams.json"))}; rk = t[t.team_id.isin(d1)].groupby("team_id")[["oreb", "oast"]].mean().rank(ascending=False)   # 1 = allows the most
    for k in T: T[k]["rk"] = [int(rk.loc[ids[k], "oreb"]), int(rk.loc[ids[k], "oast"]), len(rk)]
    return {"at": now.strftime("%Y-%m-%dT%H:%MZ"), "through": out["through"], "lg": [r2(t.reb.mean()), r2(t.ast.mean())], "teams": T}
