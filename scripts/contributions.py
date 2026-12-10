#!/usr/bin/env python3
"""Render an all-time 3D contribution card (profile/contributions.svg) from the GitHub GraphQL API.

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
    return {"total": total, "current": cur, "longest": longest, "first": first, "months": months, "best": best}


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;")


def render(s, today):
    """Project the monthly series as the front edge of a wireframe terrain."""
    months = list(s["months"].items())
    peak = max(1, *(count for _, count in months))
    left, right, floor = 56, 961, 399
    step = (right - left) / max(len(months) - 1, 1)
    points = [(left + i * step, floor - 143 * count / peak)
              for i, (_, count) in enumerate(months)]

    def ridge(dx, dy):
        return "M" + " L".join(f"{x + dx:.1f} {y + dy:.1f}" for x, y in points)

    layers = []
    for depth in range(8, -1, -1):
        dx, dy = depth * 5, -depth * 3
        color = "#86f2db" if depth == 0 else "#396c80"
        layers.append(f'<path d="{ridge(dx, dy)}" stroke="{color}"/>')
    for x, y in points:
        layers.append(f'<path d="M{x:.1f} {y:.1f}l40 -24" stroke="#477d87"/>')

    labels = []
    last_x = -100
    for (month, _), (x, _) in zip(months, points):
        if (month.endswith("-01") or not labels) and x - last_x > 52:
            labels.append(f'<text x="{x:.1f}" y="427">{month[:4]}</text>')
            last_x = x
    best_month, best_value = s["best"]
    best_label = dt.date.fromisoformat(best_month + "-01").strftime("%b %Y")
    first = dt.date.fromisoformat(s["first"]).strftime("%b %Y")
    metrics = [(f"{s['total']:,}", "TOTAL CONTRIBUTIONS", f"since {first}"),
               (s["current"], "CURRENT STREAK", "days"),
               (s["longest"], "LONGEST STREAK", "days"),
               (f"{best_value:,}", "BEST MONTH", best_label)]
    stats = []
    for i, (value, label, detail) in enumerate(metrics):
        stats.append(f'<g transform="translate({left+i*243} 0)"><text y="99">{label}</text>'
                     f'<text y="147" class="value">{value}</text><text y="174">{detail}</text></g>')
    profile = ridge(0, 0)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1056 472" role="img" aria-labelledby="title desc">
<title id="title">Contribution telemetry · {s['total']:,} contributions</title>
<desc id="desc">A light traces monthly contributions from {first}. Current streak {s['current']} days, longest streak {s['longest']} days, best month {best_label} with {best_value}.</desc>
<defs>
  <linearGradient id="sky" x2="1" y2="1"><stop stop-color="#101c28"/><stop offset=".6" stop-color="#111828"/><stop offset="1" stop-color="#172637"/></linearGradient>
  <linearGradient id="face" x2="0" y2="1"><stop stop-color="#479da0" stop-opacity=".5"/><stop offset="1" stop-color="#152b36" stop-opacity=".25"/></linearGradient>
  <filter id="halo" x="-10%" width="120%" y="-60%" height="220%"><feGaussianBlur stdDeviation="3"/></filter>
</defs>
<style>
text{{font:14px monospace;fill:#b4c9d0}} .value{{font:46px system-ui,sans-serif;fill:#f2f8f3}}
.trace{{stroke-dasharray:5 95;animation:travel 9s linear infinite}}
@keyframes travel{{from{{stroke-dashoffset:5}}to{{stroke-dashoffset:-95}}}}
@media(prefers-reduced-motion:reduce){{.trace{{animation:none;stroke-dasharray:none}}}}
</style>
<rect width="1056" height="472" rx="14" fill="url(#sky)"/>
<path d="M32 49V28h22m948 0h22v21M32 422v22h22m948 0h22v-22" stroke="#56818a" fill="none"/>
<text x="56" y="52" style="font-size:19px;fill:#b6f5de">Contribution telemetry</text>
<text x="1000" y="52" text-anchor="end">UPDATED {today.isoformat()}</text>
{''.join(stats)}
<path d="M56 196H1000" stroke="#354d58"/>
<text x="56" y="226">Monthly activity</text>
<path d="{profile} L{points[-1][0]:.1f} {floor} H{left}Z" fill="url(#face)"/>
<g fill="none" stroke-linejoin="round">{''.join(layers)}
<path d="{profile}" pathLength="100" class="trace" stroke="#67ffd6" stroke-width="5" filter="url(#halo)"/>
<path d="{profile}" pathLength="100" class="trace" stroke="#e2fff8" stroke-width="2.5"/></g>
{''.join(labels)}
</svg>"""


def self_test():
    t = dt.date(2026, 11, 29)
    days = {"2026-11-25": 0, "2026-11-26": 2, "2026-11-27": 1, "2026-11-28": 3, "2026-11-29": 0,
            "2025-01-01": 1, "2025-01-02": 1, "2025-01-03": 1, "2025-01-04": 1, "2026-12-01": 9}
    s = summarise(days, t)
    assert s["total"] == 10, s  # future day excluded
    assert s["current"] == 3, s  # empty today doesn't break the streak
    assert s["longest"] == 4, s
    assert s["first"] == "2025-01-01" and list(s["months"])[0] == "2025-01" and list(s["months"])[-1] == "2026-11"
    assert s["best"] == ("2026-11", 6), s
    assert "<svg" in render(s, t)
    print("self-test ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        self_test()
        sys.exit()
    user = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else "profile/contributions.svg"
    token = os.environ.get("GITHUB_TOKEN") or sys.exit("GITHUB_TOKEN is required")
    today = dt.datetime.now(dt.timezone.utc).date()
    summary = summarise(fetch_days(token, user), today)
    with open(out, "w", encoding="utf-8") as f:
        f.write(render(summary, today))
    print(f"wrote {out}: {summary['total']} contributions, streak {summary['current']}/{summary['longest']}")
