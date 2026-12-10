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

# Portfolio palette (Desktop/portfolio/src/styles/_tokens.scss, dark theme).
BG, SURFACE, TEXT, MUTED, ACCENT = "#0e0e0c", "#161613", "#ecebe6", "#9c998f", "#7dd3fc"
LINE = "rgba(236,235,230,.10)"
# One calm hue per year; the newest year always gets the portfolio accent (sky).
YEAR_HUES = ["#c4b5fd", "#86efac", "#fcd34d", "#fda4af", ACCENT]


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
    W, H = 1200, 470
    months = list(s["months"].items())
    years = sorted({k[:4] for k, _ in months})
    hue = {y: YEAR_HUES[-len(years) + i] if len(years) <= len(YEAR_HUES) else YEAR_HUES[i % len(YEAR_HUES)]
           for i, y in enumerate(years)}
    peak = max([v for _, v in months] + [1])

    # Chart geometry: oblique 3D bars on a floor.
    left, right, base_y, max_h, depth = 70, W - 90, 400, 190, 10
    n = max(len(months), 1)
    slot = (right - left) / n
    bw = max(min(slot * 0.62, 26), 4)

    def shade(hex_, f):
        r, g, b = (int(hex_[i:i + 2], 16) for i in (1, 3, 5))
        return "#%02x%02x%02x" % tuple(max(0, min(255, int(c * f))) for c in (r, g, b))

    bars, labels = [], []
    for i, (key, v) in enumerate(months):
        x = left + i * slot + (slot - bw) / 2
        h = max(v / peak * max_h, 2)
        c = hue[key[:4]]
        top = base_y - h
        is_now = key == f"{today.year}-{today.month:02d}"
        bars.append(
            f'<g class="bar" style="animation-delay:{i * 0.06:.2f}s"><title>{key}: {v} contributions</title>'
            f'<path d="M{x + bw:.1f} {base_y}l{depth} -{depth}V{top - depth:.1f}l-{depth} {depth}Z" fill="{shade(c, .55)}"/>'
            f'<rect x="{x:.1f}" y="{top:.1f}" width="{bw:.1f}" height="{h:.1f}" fill="{shade(c, .82)}"/>'
            f'<path d="M{x:.1f} {top:.1f}l{depth} -{depth}h{bw:.1f}l-{depth} {depth}Z" fill="{c}"/>'
            + (f'<circle class="pulse" cx="{x + bw / 2 + depth / 2:.1f}" cy="{top - depth - 12:.1f}" r="4" fill="{c}"/>' if is_now else "")
            + "</g>"
        )
        if key.endswith("-01") or i == 0:
            labels.append(f'<text x="{x:.1f}" y="{base_y + 30}" class="yr" fill="{c}">{key[:4]}</text>')

    first = dt.date.fromisoformat(s["first"]).strftime("%b %Y")
    best_key, best_val = s["best"]
    best_lbl = dt.date.fromisoformat(best_key + "-01").strftime("%b %Y") if best_key else "—"
    stats = [
        (f"{s['total']:,}", "Total contributions", f"since {first}"),
        (f"{s['current']}", "Current streak", "days in a row"),
        (f"{s['longest']}", "Longest streak", "days"),
        (f"{best_val:,}", "Best month", best_lbl),
    ]
    stat_svg = []
    for i, (big, lbl, sub) in enumerate(stats):
        x = 70 + i * 270
        stat_svg.append(
            f'<g transform="translate({x} 0)">'
            + (f'<line x1="-28" y1="70" x2="-28" y2="140" stroke="{LINE}"/>' if i else "")
            + f'<text y="72" class="lbl">{esc(lbl).upper()}</text>'
            f'<text y="124" class="big">{esc(big)}</text>'
            f'<text y="148" class="sub">{esc(sub)}</text></g>'
        )
    grid = "".join(
        f'<line x1="{left}" x2="{right + depth}" y1="{base_y - max_h * f:.0f}" y2="{base_y - max_h * f:.0f}" stroke="{LINE}" stroke-dasharray="2 6"/>'
        for f in (0.25, 0.5, 0.75, 1)
    )
    legend = "".join(
        f'<g transform="translate({W - 90 - (len(years) - i) * 78} 40)"><rect width="10" height="10" rx="2" y="-9" fill="{hue[y]}"/>'
        f'<text x="16" class="sub">{y}</text></g>'
        for i, y in enumerate(years)
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="t">
<title id="t">All-time GitHub contributions: {s['total']:,} since {first}; current streak {s['current']} days, longest {s['longest']} days.</title>
<style>
text{{font-family:Inter,'Segoe UI',-apple-system,Roboto,Helvetica,Arial,sans-serif}}
.big{{font-family:'Instrument Serif',Georgia,'Times New Roman',serif;font-size:48px;fill:{TEXT}}}
.lbl{{font-family:'JetBrains Mono',Consolas,'SF Mono',Menlo,monospace;font-size:12px;letter-spacing:2px;fill:{ACCENT}}}
.sub{{font-size:14px;fill:{MUTED}}}
.yr{{font-family:'JetBrains Mono',Consolas,Menlo,monospace;font-size:13px}}
.bar{{animation:breathe 6s ease-in-out infinite}}
@keyframes breathe{{0%,100%{{opacity:1}}50%{{opacity:.78}}}}
.pulse{{transform-box:fill-box;transform-origin:center;animation:pulse 1.8s ease-in-out infinite}}
@keyframes pulse{{0%,100%{{transform:scale(1);opacity:1}}50%{{transform:scale(1.6);opacity:.4}}}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}
</style>
<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="20" fill="{BG}" stroke="{LINE}"/>
{legend}
{''.join(stat_svg)}
<line x1="70" x2="{W - 70}" y1="180" y2="180" stroke="{LINE}"/>
{grid}
<path d="M{left} {base_y}h{right - left}l{depth} -{depth}" fill="none" stroke="{MUTED}" stroke-opacity=".5"/>
{''.join(bars)}
{''.join(labels)}
<text x="{W - 70}" y="{H - 22}" text-anchor="end" class="sub" font-size="12">monthly contributions · updated {today.isoformat()}</text>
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
