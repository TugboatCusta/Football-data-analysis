# Check which data sources answer from this machine, with the same addresses and headers the loaders use.
# Made for GitHub Actions, to see whether any source blocks cloud servers. It needs only requests.
# One or two small requests per source. Nothing is saved, the database isn't touched and no Firecrawl credits are used.
# Sportmonks and Firecrawl are checked only when their keys are set.

import csv
import io
import os
import sys
import time
from datetime import date

import requests

FPL = "https://fantasy.premierleague.com/api/"
RAW = "https://raw.githubusercontent.com/"
AGENT = {"User-Agent": "Mozilla/5.0"}


# a season starts in August, so Jan-Jun belongs to the season that started last year (as in refresh.py)
def season_code(today):
    start = today.year if today.month >= 7 else today.year - 1
    return f"{start % 100:02d}{(start + 1) % 100:02d}"


def get(url, **kwargs):
    r = requests.get(url, timeout=60, **kwargs)
    # the address is left out, so a message can never show a key
    if r.status_code != 200:
        raise ValueError(f"HTTP {r.status_code}")
    return r


# A block page can still answer 200, so each check reads the data instead of trusting the status.
def football_data():
    code = season_code(date.today())
    text = get(f"https://www.football-data.co.uk/mmz4281/{code}/E0.csv", headers=AGENT).content.decode("utf-8-sig")
    rows = [r for r in csv.DictReader(io.StringIO(text)) if r.get("FTR")]
    return f"{len(rows)} results, latest {rows[-1]['Date']}"


def fpl_fixtures():
    rows = get(FPL + "fixtures/", headers=AGENT).json()
    done = [f["kickoff_time"] for f in rows if f["finished"]]
    if len(rows) != 380:
        raise ValueError(f"expected 380 fixtures, got {len(rows)}")
    return f"{len(done)} of 380 finished, latest {max(done, default='none')[:10]}"


def fpl_players():
    players = get(FPL + "bootstrap-static/", headers=AGENT).json()["elements"]
    matches = get(f"{FPL}element-summary/{players[0]['id']}/", headers=AGENT).json()["history"]
    return f"{len(players)} players, match-by-match history works ({len(matches)} rows for one player)"


def fpl_archive():
    text = get(RAW + "vaastav/Fantasy-Premier-League/master/data/2024-25/teams.csv", headers=AGENT).text
    return f"{len(list(csv.DictReader(io.StringIO(text))))} teams in 2024-25"


def openfootball():
    matches = get(RAW + "openfootball/football.json/master/2019-20/en.1.json").json()["matches"]
    return f"{len(matches)} matches in 2019-20"


# only the first bytes: the files are large and the loader needs no login either
def kaggle_copy():
    url = "https://pub-e682421888d945d684bcae8890b0ec20.r2.dev/data/players.csv.gz"
    with get(url, headers=AGENT, stream=True) as r:
        if r.raw.read(2) != b"\x1f\x8b":
            raise ValueError("not a gzip file")
        return f"players file available, changed {r.headers.get('Last-Modified', 'date unknown')}"


def sportmonks():
    r = get("https://api.sportmonks.com/v3/football/leagues", params={"per_page": 50},
            headers={"Authorization": os.environ["SPORTMONKS_API_TOKEN"]}).json()
    names = [x["name"] for x in r.get("data", [])]
    return f"key works. Premier League {'available' if 'Premier League' in names else 'NOT available'}. Leagues: {', '.join(names)}"


# the usage check is free; it never asks Firecrawl to visit a page
def firecrawl():
    r = get("https://api.firecrawl.dev/v2/team/credit-usage",
            headers={"Authorization": f"Bearer {os.environ['FIRECRAWL_API_KEY']}"}).json()
    return f"key works, {r['data']['remainingCredits']} credits left"


CHECKS = [
    ("football-data.co.uk", football_data, None),
    ("FPL fixtures", fpl_fixtures, None),
    ("FPL players", fpl_players, None),
    ("FPL archive", fpl_archive, None),
    ("openfootball", openfootball, None),
    ("Kaggle dataset copy", kaggle_copy, None),
    ("Sportmonks", sportmonks, "SPORTMONKS_API_TOKEN"),
    ("Firecrawl", firecrawl, "FIRECRAWL_API_KEY"),
]


def run(check):
    # a second try, so one dropped connection isn't reported as a block
    for attempt in range(2):
        try:
            return True, check()
        except requests.RequestException as e:
            detail = type(e).__name__
        except Exception as e:
            detail = f"{type(e).__name__}: {e}" if not isinstance(e, ValueError) else str(e)
        if attempt == 0:
            time.sleep(5)
    return False, detail[:150]


def main():
    lines, failed = ["| Source | Result | Detail |", "|---|---|---|"], 0
    for name, check, key in CHECKS:
        if key and not os.getenv(key):
            result, detail = "Skipped", f"{key} isn't set"
        else:
            ok, detail = run(check)
            result = "Works" if ok else "FAILED"
            failed += not ok
        print(f"{result:8} {name}: {detail}", flush=True)
        lines.append(f"| {name} | {result} | {detail.replace('|', '/')} |")
    # GitHub shows this table on the run's page
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    sys.exit(f"{failed} source(s) failed." if failed else 0)


if __name__ == "__main__":
    main()
