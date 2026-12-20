"""Build profile graphics from GitHub aggregate data."""

import json
import subprocess
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from html import escape
from pathlib import Path


def fetch(fields):
    query = '{ user(login:"baliksjosay") { ' + fields + " } }"
    result = subprocess.check_output(["gh", "api", "graphql", "-f", "query=" + query])
    return json.loads(result)["data"]["user"]


today = datetime.now(timezone.utc).date()
joined = date.fromisoformat(fetch("createdAt")["createdAt"][:10])
fields = []
for year in range(joined.year, today.year + 1):
    first = max(date(year, 1, 1), joined)
    last = min(date(year, 12, 31), today)
    fields.append(f"""
    y{year}: contributionsCollection(from:"{first}T00:00:00Z", to:"{last}T23:59:59Z") {{
      contributionCalendar {{ weeks {{ contributionDays {{ date contributionCount }} }} }}
    }}""")

history = {}
for collection in fetch(" ".join(fields)).values():
    for week in collection["contributionCalendar"]["weeks"]:
        for day in week["contributionDays"]:
            history[date.fromisoformat(day["date"])] = day["contributionCount"]
if len(history) != (today - joined).days + 1 or min(history) != joined or max(history) != today:
    raise ValueError("Incomplete history")

run = longest = current = 0
for day, count in sorted(history.items()):
    run = run + 1 if count else 0
    if run > longest:
        longest, best_end = run, day
    # An unfinished day does not break yesterday's streak.
    if day < today or count:
        current, current_end = run, day

# Only refresh private aggregates explicitly from the owner's authenticated CLI.
# Scheduled runs use the combined snapshot without requiring private credentials.
snapshot = Path(".github/repository-totals.json")
if "--refresh-repositories" in sys.argv:

    def query(q):
        return json.loads(
            subprocess.check_output(["gh", "api", "graphql", "-f", "query={viewer{login " + q + "}}"])
        )["data"]["viewer"]

    cursor = None
    langs = Counter()
    stars = private = count = 0
    while True:
        user = query(
            """repositories(first:40,ownerAffiliations:OWNER,after:CURSOR){
        totalCount pageInfo{hasNextPage endCursor}
        nodes{isPrivate isFork stargazerCount languages(first:50){pageInfo{hasNextPage} edges{size node{name}}}}
        }""".replace("CURSOR", json.dumps(cursor))
        )
        if user["login"] != "baliksjosay":
            raise ValueError("Unexpected account")
        data = user["repositories"]
        for repo in data["nodes"]:
            count += 1
            private += repo["isPrivate"]
            stars += repo["stargazerCount"]
            if repo["isFork"]:
                continue
            assert not repo["languages"]["pageInfo"]["hasNextPage"]
            for e in repo["languages"]["edges"]:
                langs[e["node"]["name"]] += e["size"]
        if not data["pageInfo"]["hasNextPage"]:
            break
        cursor = data["pageInfo"]["endCursor"]
    if count != data["totalCount"] or not private:
        raise ValueError("Private repository access required")

    total = sum(langs.values())
    top = langs.most_common(5)
    if langs["Rust"] and "Rust" not in dict(top):
        top[-1] = ("Rust", langs["Rust"])
    shares = {name: round(10000 * size / total) for name, size in top}
    shares["Other"] = 10000 - sum(shares.values())
    snapshot.write_text(
        json.dumps(
            {"date": today.isoformat(), "repositories": count, "stars": stars, "basis_points": shares},
            indent=2,
        )
        + "\n"
    )

stats = json.loads(snapshot.read_text())
languages = stats["basis_points"]
as_of = date.fromisoformat(stats["date"]).strftime("%d %b %Y")

start_day = today - timedelta(days=364)
days = [history[start_day + timedelta(days=i)] for i in range(365)]
weekly = [days[0]] + [sum(days[i : i + 7]) for i in range(1, 365, 7)]
start, end = [d.strftime("%d %b %Y") for d in (start_day, today)]
metrics = [
    ("Past 365 days", sum(weekly)),
    ("Active days", sum(day > 0 for day in days)),
    ("Owned repos", stats["repositories"]),
    ("Stars earned", stats["stars"]),
]
svg = [
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 265" width="1000" height="265" font-family="Arial, sans-serif">',
    '<rect width="1000" height="265" rx="20" fill="#0c203b"/>',
]
for i, (label, value) in enumerate(metrics):
    x = 125 + i * 250
    svg.append(
        f'<text x="{x}" y="62" fill="#fff" font-size="43" font-weight="bold" text-anchor="middle">{value:,}</text>'
    )
    svg.append(f'<text x="{x}" y="94" fill="#bcd6e5" font-size="22" text-anchor="middle">{label}</text>')
step = 916 / len(weekly)
for i, count in enumerate(weekly):
    height = max(2, round(85 * count / max(weekly)))
    color = "#ffc382" if count == max(weekly) else "#69e0c5"
    svg.append(
        f'<rect x="{42 + i * step:.1f}" y="{203 - height}" width="{step - 4:.1f}" height="{height}" rx="2" fill="{color}"/>'
    )
svg.extend(
    [
        '<text x="42" y="240" font-size="20" fill="#bcd6e5">Weekly contributions</text>',
        f'<text x="958" y="240" text-anchor="end" font-size="20" fill="#bcd6e5">{start} – {end}</text>',
        "</svg>",
    ]
)
Path("assets/activity.svg").write_text("\n".join(svg) + "\n")


def span(length, finish):
    if not length:
        return "No active streak"
    begin = finish - timedelta(days=length - 1)
    return f"{begin:%d %b %Y} – {finish:%d %b %Y}"


def label(x, y, value, size=21, color="#bcd6e5", anchor="middle", weight="normal"):
    svg.append(
        f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}" font-weight="{weight}">{escape(str(value))}</text>'
    )


svg = [
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 382" width="1000" height="382" font-family="Arial, sans-serif">',
    '<rect width="1000" height="382" rx="20" fill="#0c203b"/>',
    '<path d="M42 165H958 M333 32V133 M667 32V133" stroke="#30516b" stroke-width="2"/>',
]
for x, name, amount, detail, color in [
    (167, "All-time contributions", f"{sum(history.values()):,}", f"Since {joined:%d %b %Y}", "#fff"),
    (
        500,
        "Current streak",
        f"{current} day" + ("" if current == 1 else "s"),
        span(current, current_end),
        "#69e0c5",
    ),
    (833, "Longest streak", f"{longest} days", span(longest, best_end), "#ffc382"),
]:
    label(x, 44, name, 23)
    label(x, 98, amount, 45, color, weight="bold")
    label(x, 132, detail, 19)
    print(name, amount, detail)

label(42, 208, "Most used languages", 26, "#fff", "start", "bold")
label(958, 208, f"Public + private · by bytes · {as_of}", 20, anchor="end")
total = sum(languages.values())
items = list(languages.items())
colors = ["#69e0c5", "#ffc382", "#90bcff", "#d3abff", "#fb91a5", "#bbd0de"]
left = 42
for i, (name, size) in enumerate(items):
    width = 916 * size / total
    x, y = 42 + (i % 3) * 320, 303 + (i // 3) * 48
    svg.append(f'<rect x="{left:.2f}" y="233" width="{width:.2f}" height="21" fill="{colors[i]}"/>')
    svg.append(f'<circle cx="{x + 8}" cy="{y - 7}" r="8" fill="{colors[i]}"/>')
    label(x + 28, y, name, 22, "#fff", "start")
    label(x + 275, y, f"{size / total:.2%}", 22, anchor="end")
    left += width
svg.append("</svg>")
Path("assets/summary.svg").write_text("\n".join(svg) + "\n")
