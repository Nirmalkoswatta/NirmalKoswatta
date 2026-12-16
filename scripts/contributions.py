#!/usr/bin/env python3
"""Render an all-time contribution card (profile/skyline.svg) from the GitHub GraphQL API.

GitHub's contribution calendar is limited to one year per query, so we fetch every
contribution year and stitch the days together. Stdlib only.
Usage: GITHUB_TOKEN=... python scripts/contributions.py <username> [out.svg]
       python scripts/contributions.py --self-test
"""
import datetime as dt
import json
import os
import sys
import urllib.request
from collections import OrderedDict

API = "https://api.github.com/graphql"
ACTIVITY_LEVELS = (1, 6, 25, 75)


def gql(token, query, variables):
    req = urllib.request.Request(
        API,
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": "profile-contrib-card"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.load(r)
    if body.get("errors"):
        raise SystemExit(f"GraphQL error: {body['errors']}")
    return body["data"]


def fetch_days(token, user):
    years = gql(token, "query($u:String!){user(login:$u){contributionsCollection{contributionYears}}}", {"u": user})
    years = sorted(years["user"]["contributionsCollection"]["contributionYears"])
    q = """query($u:String!,$f:DateTime!,$t:DateTime!){user(login:$u){contributionsCollection(from:$f,to:$t){
           contributionCalendar{weeks{contributionDays{date contributionCount}}}}}}"""
    days = {}
    for y in years:
        d = gql(token, q, {"u": user, "f": f"{y}-01-01T00:00:00Z", "t": f"{y}-12-31T23:59:59Z"})
        for w in d["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]:
            for day in w["contributionDays"]:
                days[day["date"]] = day["contributionCount"]
    return days


def summarise(days, today):
    """days: {'YYYY-MM-DD': count}. Returns totals, streaks and monthly buckets."""
    dates = sorted(d for d in days if d <= today.isoformat())
    total = sum(days[d] for d in dates)
    longest = run = 0
    for d in dates:
        run = run + 1 if days[d] else 0
        longest = max(longest, run)
    # Current streak: today may still be empty, so start counting from yesterday in that case.
    cur, day = 0, today
    if not days.get(day.isoformat()):
        day -= dt.timedelta(days=1)
    while days.get(day.isoformat()):
        cur += 1
        day -= dt.timedelta(days=1)
    first = next((d for d in dates if days[d]), today.isoformat())
    months = OrderedDict()
    y, m = int(first[:4]), int(first[5:7])
    while (y, m) <= (today.year, today.month):
        months[f"{y}-{m:02d}"] = 0
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    for d in dates:
        if d[:7] in months:
            months[d[:7]] += days[d]
    best = max(months.items(), key=lambda kv: kv[1]) if months else ("", 0)
    start = today - dt.timedelta(days=195)
    recent = [days.get((start + dt.timedelta(days=i)).isoformat(), 0) for i in range(196)]
    return {"total": total, "current": cur, "longest": longest, "first": first,
            "months": months, "best": best, "recent": recent,
            "start": start.isoformat(), "end": today.isoformat()}


def skyline(s):
    # Each week is a column. Draw the back row first so the near faces occlude it.
    import math

    days = s["recent"]
    peak = max(max(days), 1)
    towers = []
    for row in range(7):
        for week in range(28):
            count = days[week * 7 + row]
            level = math.log1p(count) / math.log1p(peak)
            h = round(117 * level) + 3
            x, y = 51 + 37 * week + 12 * row, 302 + row * 17
            tone = sum(count >= threshold for threshold in ACTIVITY_LEVELS)
            towers.append(
                f'<g transform="translate({x} {y})" class="t{tone}">'
                f'<path d="M0 0h32v-{h}l-9 -12h-32v{h}Z" fill="#061329"/>'
                f'<path d="M0 0h32v-{h}H0Z" fill="url(#wall{tone})"/>'
                f'<path d="M0 0l-9 -12v-{h}l9 12Z" opacity=".48"/>'
                f'<path d="M0 -{h}h32l-9 -12h-32Z"/>'
                f'<path d="M2 -3v-{max(0,h-6)}" stroke="#07142c" stroke-opacity=".28" stroke-width="58" stroke-dasharray="1 6" transform="translate(14) scale(.5 1)"/>'
                f'<path class="sweep" style="animation-delay:{week * .18:.2f}s" '
                f'd="M0 -{h}h32l-9 -12h-32Z"/></g>'
            )
    return "\n".join(towers)


def render(s):
    first = dt.date.fromisoformat(s["first"]).strftime("%b %Y")
    best_key, best_val = s["best"]
    best_lbl = dt.date.fromisoformat(best_key + "-01").strftime("%b %Y")
    stats = [
        ("Contributions", f"{s['total']:,}", f"since {first}"),
        ("Current streak", f"{s['current']}", "days"),
        ("Longest streak", f"{s['longest']}", "days"),
        ("Best month", f"{best_val:,}", best_lbl),
    ]
    labels = "".join(
        f'<g transform="translate({44 + i * 294} 0)">'
        f'<text y="44" class="label">{title.upper()}</text>'
        f'<text y="109" class="value">{value}</text>'
        f'<text y="139">{sub}</text></g>'
        for i, (title, value, sub) in enumerate(stats)
    )
    colors = ["#1e3855", "#8bcfff", "#36d6a0", "#ffd15c", "#ff7066"]
    styles = "".join(f".t{i}{{fill:{c}}}" for i, c in enumerate(colors))
    legend = "".join(
        f'<rect x="{148 + i * 104}" y="-9" width="17" height="17" rx="2" fill="{colors[i + 1]}"/>'
        f'<text x="{176 + i * 104}" y="7">{threshold}+</text>'
        for i, threshold in enumerate(ACTIVITY_LEVELS)
    )
    walls = "".join(
        f'<linearGradient id="wall{i}" x2="0" y2="1">'
        f'<stop stop-color="{c}" stop-opacity=".76"/>'
        '<stop offset="1" stop-color="#0b244a"/></linearGradient>'
        for i, c in enumerate(colors)
    )
    return f"""<!-- profile/skyline.svg -->
<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="492" viewBox="0 0 1200 492" role="img" aria-labelledby="title desc">
<title id="title">{s['total']:,} contributions since {first}. Streaks in days, current {s['current']}, longest {s['longest']}. Best month {best_lbl}, {best_val:,}.</title>
<desc id="desc">Daily contributions for 28 weeks ending {s['end']}. Height uses a logarithmic scale. The highest day had {max(s['recent'])} contributions.</desc>
<defs>{walls}</defs>
<style>
text{{font:20px Consolas,monospace;fill:#b1cee9}}
.label{{font-size:21px;letter-spacing:1px;fill:#a3cee8}}
.value{{font:700 58px 'Segoe UI',Arial,sans-serif;fill:#f4f5ef}}
{styles}
.sweep{{fill:#edffff;opacity:0}}
@media(prefers-reduced-motion:no-preference){{.sweep{{animation:scan 8s linear infinite}}}}
@keyframes scan{{0%,12%,100%{{opacity:0}}4%{{opacity:.78}}}}
</style>
<rect width="1200" height="492" rx="12" fill="#060d1d"/>
{labels}
<path stroke="#244467" d="M44 165H1156"/>
{skyline(s)}
<text x="44" y="464">{s['start']}</text>
<g transform="translate(334 457)">
<text y="7">28 WEEKS</text>
{legend}
</g>
<text x="1156" y="464" text-anchor="end">{s['end']}</text>
</svg>
"""


def self_test():
    t = dt.date(2026, 11, 29)
    days = {"2026-11-25": 0, "2026-11-26": 2, "2026-11-27": 1, "2026-11-28": 3, "2026-11-29": 0,
            "2025-01-01": 1, "2025-01-02": 1, "2025-01-03": 1, "2025-01-04": 1, "2026-12-01": 9}
    s = summarise(days, t)
    assert s["total"] == 10, s  # future day excluded
    assert s["current"] == 3, s  # empty today doesn't break the streak
    assert s["longest"] == 4, s
    assert s["first"] == "2025-01-01" and next(iter(s["months"])) == "2025-01" and next(reversed(s["months"])) == "2026-11"
    assert s["best"] == ("2026-11", 6), s
    from xml.etree import ElementTree

    assert len(s["recent"]) == 196 and s["recent"][-4:] == [2, 1, 3, 0]
    for sample in (s, summarise({}, t)):
        svg = render(sample)
        ElementTree.fromstring(svg)
        assert svg.count('class="sweep"') == 196
    print("self-test ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        self_test()
        sys.exit()
    user = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else "profile/skyline.svg"
    token = os.environ.get("GITHUB_TOKEN") or sys.exit("GITHUB_TOKEN is required")
    today = dt.datetime.now(dt.UTC).date()
    summary = summarise(fetch_days(token, user), today)
    with open(out, "w", encoding="utf-8") as f:
        f.write(render(summary))
    print(f"wrote {out}: {summary['total']} contributions, streak {summary['current']}/{summary['longest']}")
