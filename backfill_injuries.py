"""One-time download of the NBA's public pregame injury reports, 2021-22 on. Saves plain text for later parsing."""
import gzip, json, os, subprocess, sys, threading, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

BASE = "https://ak-static.cms.nba.com/referee/injury/Injury-Report_"
OUT = "docs/history/nba_injury_reports.jsonl.gz"
SEASONS = [("2021-10-18", "2022-06-17"), ("2022-10-17", "2023-06-13"), ("2023-10-23", "2024-06-18"),
           ("2024-10-21", "2025-06-23"), ("2025-10-20", "2026-06-22"), ("2026-10-19", "2026-12-24")]
SLOTS = [("01", "PM"), ("05", "PM")]  # early afternoon, and shortly before most games (Eastern)
stats, lock = {"ok": 0, "none": 0, "error": 0}, threading.Lock()


def fetch(url):
    """Returns the file, None when it does not exist, or raises."""
    for i in range(3):
        try:
            time.sleep(0.4)
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (courtline-history)"}), timeout=30) as r:
                b = r.read()
                return b if b[:4] == b"%PDF" else None
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):  # this host answers 403 for files that do not exist
                return None
            if i == 2:
                raise
        except Exception:
            if i == 2:
                raise
        time.sleep(3 * (i + 1))


def one(job):
    day, (hh, ap) = job
    names = [f"{day}_{hh}{ap}", f"{day}_{hh}_00{ap}"]
    if day >= "2025-12-01":
        names.reverse()
    try:
        for n in names:
            b = fetch(BASE + n + ".pdf")
            if b:
                t = subprocess.run(["pdftotext", "-layout", "-", "-"], input=b, capture_output=True, check=True).stdout.decode("utf8", "replace")
                with lock:
                    stats["ok"] += 1
                return {"day": day, "slot": hh + ap, "file": n, "text": t}
        with lock:
            stats["none"] += 1
    except Exception as e:
        with lock:
            stats["error"] += 1
            if stats["error"] <= 5:
                print("error", day, hh + ap, str(e)[:120], flush=True)
    return None


def main():
    jobs = []
    for a, b in SEASONS:
        d, end = date.fromisoformat(a), date.fromisoformat(b)
        while d <= end:
            jobs += [(d.isoformat(), s) for s in SLOTS]
            d += timedelta(days=1)
    probe = [one(j) for j in [("2022-01-12", SLOTS[1]), ("2024-01-10", SLOTS[1]), ("2026-01-14", SLOTS[1]), ("2026-12-23", SLOTS[1])]]
    print("probe", [bool(p) for p in probe], flush=True)
    if not any(probe):
        print("The site did not return any known report, stopping.")
        return 1
    with ThreadPoolExecutor(3) as ex:
        rows = [r for r in ex.map(one, jobs) if r]
    rows.sort(key=lambda r: (r["day"], r["slot"]))
    os.makedirs("docs/history", exist_ok=True)
    with gzip.open(OUT, "wt", encoding="utf8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(stats, "saved", len(rows), "bytes", os.path.getsize(OUT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
