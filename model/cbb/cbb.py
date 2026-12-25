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
