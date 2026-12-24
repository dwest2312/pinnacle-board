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
    return r

def main():
    try: old = json.load(open(OUT))
    except Exception: old = {"leagues": {}}
    res, bad = {"version": 5, "leagues": dict(old.get("leagues", {}))}, []
    for n in ("nba", "nfl"):
        try:
            t = time.time(); r = league(n); r["generated_utc"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"); res["leagues"][n.upper()] = r; print(n, len(r["rows"]), "games", round(time.time() - t), "s", flush=True)
        except Exception as e: bad.append(n); print("FAILED", n, repr(e)[:400], flush=True)   # the last good numbers stay, with their own time
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT + ".tmp", "w") as f: json.dump(res, f, separators=(",", ":"))
    os.replace(OUT + ".tmp", OUT); return 1 if bad else 0

if __name__ == "__main__": sys.exit(main())
