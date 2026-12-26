"""Builds Courtline's NBA and NFL score projections and writes docs/data/projections.json.
Settings are frozen (tuned on seasons through 2022). Graded once on later seasons: better than the old model, no edge over the betting line."""
import datetime as dt, json, os, shutil, subprocess, sys, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
CACHE = os.environ.get("MODEL_CACHE", os.path.join(ROOT, ".cache")); WORK = os.environ.get("MODEL_WORK", "/tmp/courtline-model")
OUT = os.path.join(ROOT, "docs/data/projections.json"); HIST = os.path.join(ROOT, "docs/history")
SD = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/"; NV = "https://github.com/nflverse/nflverse-data/releases/download/"
now = dt.datetime.now(dt.timezone.utc); NBA_Y = now.year + (now.month >= 9); NFL_Y = now.year - (now.month < 8)

def fetch(job):
    url, path, fresh = job
    if os.path.exists(path) and not fresh: return
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "courtline"}), timeout=120) as r, open(path + ".tmp", "wb") as f: shutil.copyfileobj(r, f)
            os.replace(path + ".tmp", path); return
        except urllib.error.HTTPError as e:
            if e.code == 404 and fresh and not os.path.exists(path): return   # a new season's file does not exist until its first games
            if i == 3: raise RuntimeError(f"{url}: {e}")
            time.sleep(5 * (i + 1))
        except Exception as e:
            if i == 3: raise RuntimeError(f"{url}: {e}")
            time.sleep(5 * (i + 1))

def go(cmd, cwd): subprocess.run(cmd, cwd=cwd, check=True)

def league(name):
    w = f"{WORK}/{name}"; shutil.rmtree(w, ignore_errors=True); shutil.copytree(f"{HERE}/{name}", w); c = f"{CACHE}/{name}"; os.makedirs(c, exist_ok=True); jobs = []
    if name == "nba":
        for y in range(2010, NBA_Y + 1):
            for k, u in (("pb", "espn_nba_player_boxscores/player_box"), ("tb", "espn_nba_team_boxscores/team_box")): jobs.append((f"{SD}{u}_{y}.csv", f"{c}/{k}_{y}.csv", y == NBA_Y))
    else:
        for y in range(2009, NFL_Y + 1):
            fr = y == NFL_Y
            jobs += [(f"{NV}pbp/play_by_play_{y}.parquet", f"{c}/pbp_{y}.parquet", fr), (f"{NV}injuries/injuries_{y}.csv", f"{c}/inj_{y}.csv", fr), (f"{NV}weekly_rosters/roster_weekly_{y}.csv", f"{c}/ros_{y}.csv", fr)]
            if y >= 2012: jobs.append((f"{NV}snap_counts/snap_counts_{y}.csv", f"{c}/snap_{y}.csv", fr))
        jobs.append((f"{NV}schedules/games.csv", f"{c}/games.csv", True))
    with ThreadPoolExecutor(4) as ex: list(ex.map(fetch, jobs))
    for f in os.listdir(c):
        if not f.endswith(".tmp"): os.symlink(f"{c}/{f}", f"{w}/{f}")
    up = name.upper(); shutil.copy(f"{HIST}/injuries_{up}_now.json", w)
    for s in ("feat", "kf2") if name == "nba" else ("kf2",):
        fast = [] if s == "feat" else ["-ffast-math", "-fno-finite-math-only"]
        go(["gcc", "-O3", *fast, "-shared", "-fPIC", "-o", s + ".so", s + ".c", "-lm"], w)
    if name == "nba":
        os.symlink(HIST, f"{w}/lines"); go([sys.executable, "prep.py"], w); go([sys.executable, "upcoming.py"], w)
        go([sys.executable, "out.py"], w)
    else:
        shutil.copy(f"{HIST}/weather_NFL_now.json", w); go([sys.executable, "feat.py"], w); go([sys.executable, "out.py"], w)
    r = json.load(open(f"{w}/out.json"))
    for x in r["rows"]:
        lo, hi = ((-35, 35), (185, 275)) if name == "nba" else ((-30, 30), (25, 65))
        if not (lo[0] <= x["margin"] <= lo[1] and hi[0] <= x["total"] <= hi[1]): raise ValueError(f"implausible projection {x}")
    try: extra(name, w, r["rows"])
    except Exception as e: print("no matchup facts", name, repr(e)[:200])   # facts for the page only; the projection does not use them
    return r

def extra(name, w, rows):
    """last meetings and days of rest, shown on the game page"""
    import pandas as pd
    if name == "nba":
        g = pd.read_pickle(f"{w}/g.pkl"); g = g[g.sh.notna()][["date", "a", "h", "sa", "sh"]]
    else:
        g = pd.read_csv(f"{w}/games.csv", low_memory=False); g = g[g.home_score.notna()]; g = pd.DataFrame({"date": pd.to_datetime(g.gameday), "a": g.away_team, "h": g.home_team, "sa": g.away_score, "sh": g.home_score})
    g = g.sort_values("date"); fx = lambda t: "LA" if name == "nfl" and t == "LAR" else t; un = lambda t: "LAR" if name == "nfl" and t == "LA" else t
    for x in rows:
        a, h = fx(x["a"]), fx(x["h"]); d = pd.Timestamp(x["start"]).tz_convert("America/New_York").tz_localize(None).normalize()
        q = g[((g.a == a) & (g.h == h)) | ((g.a == h) & (g.h == a))]; q = q[(q.date < d) & (q.date > d - pd.Timedelta(days=1500))].tail(5)[::-1]
        x["met"] = [[f"{r.date:%Y-%m-%d}", un(r.a), int(r.sa), un(r.h), int(r.sh)] for r in q.itertuples()]
        x["rest"] = [int((d - g[((g.a == t) | (g.h == t)) & (g.date < d)].date.max()).days) for t in (a, h)]

def college(old):
    sys.path.insert(0, f"{HERE}/cbb"); import cbb, pandas as pd
    c = f"{CACHE}/cbb"; os.makedirs(c, exist_ok=True); u = "https://raw.githubusercontent.com/sportsdataverse/hoopR-mbb-data/main/mbb/"
    fetch_all = [(f"{u}{d}/parquet/{f}_{y}.parquet", f"{c}/{f}_{y}.parquet", y == NBA_Y) for y in (NBA_Y - 1, NBA_Y) for d, f in (("schedules", "mbb_schedule"), ("team_box", "team_box"))] + [(f"{u}player_box/parquet/player_box_{NBA_Y}.parquet", f"{c}/player_box_{NBA_Y}.parquet", True)]
    with ThreadPoolExecutor(4) as ex: list(ex.map(fetch, fetch_all))
    res = cbb.build(c, NBA_Y, json.load(open(os.path.join(ROOT, "docs/data/state.json"))), old, pd.Timestamp(now))
    try:
        with open(os.path.join(ROOT, "docs/data/cbb_players.json"), "w") as f: json.dump(cbb.players(c, NBA_Y, res, pd.Timestamp(now)), f, separators=(",", ":"))
    except Exception as e: print("no college player facts", repr(e)[:300])
    try: football()
    except Exception as e: print("no college football player facts", repr(e)[:300])
    return res

def football():
    sys.path.insert(0, HERE); import cfb, pandas as pd
    c = f"{CACHE}/cfb"; os.makedirs(c, exist_ok=True); y = now.year - (now.month < 6)
    fetch((f"{SD}espn_cfb_player_box/player_box_{y}.parquet", f"{c}/box_{y}.parquet", True)); fetch((f"https://raw.githubusercontent.com/sportsdataverse/cfbfastR-data/main/schedules/csv/cfb_schedules_{y}.csv", f"{c}/sched_{y}.csv", True))
    r = cfb.players(f"{c}/box_{y}.parquet", f"{c}/sched_{y}.csv", json.load(open(f"{HERE}/cbb/teams.json")), json.load(open(os.path.join(ROOT, "docs/data/latest.json")))["games"], pd.Timestamp(now))
    if r["teams"]:
        with open(os.path.join(ROOT, "docs/data/cfb_players.json"), "w") as f: json.dump(r, f, separators=(",", ":"))
    print("cfb players", len(r["teams"]), "teams through", r["through"])

def main():
    try: old = json.load(open(OUT))
    except Exception: old = {"leagues": {}}
    res, bad = {"version": 5, "leagues": dict(old.get("leagues", {}))}, []
    for n in ("nba", "nfl", "cbb"):
        try:
            t = time.time(); r = league(n) if n != "cbb" else college(old.get("leagues", {}).get("CBB", {})); r["generated_utc"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"); res["leagues"][n.upper()] = r; print(n, len(r["rows"]), "games", round(time.time() - t), "s", flush=True)
        except Exception as e: bad.append(n); print("FAILED", n, repr(e)[:400], flush=True)   # the last good numbers stay, with their own time
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT + ".tmp", "w") as f: json.dump(res, f, separators=(",", ":"))
    os.replace(OUT + ".tmp", OUT); return 1 if bad else 0

if __name__ == "__main__": sys.exit(main())
