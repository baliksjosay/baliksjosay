"""Generate the profile card with aggregate metrics only."""
import json
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

query = """
{ user(login:"baliksjosay") {
    contributionsCollection(from: "START", to: "END") {
      contributionCalendar { totalContributions weeks { contributionDays { date contributionCount } } }
    }
    repositories(first:100,privacy:PUBLIC,ownerAffiliations:OWNER,after:CURSOR) {
      totalCount nodes { stargazerCount } pageInfo { hasNextPage endCursor }
    }
} }
"""
today = datetime.now(timezone.utc).date()
query = query.replace("START", f"{today - timedelta(days=364)}T00:00:00Z").replace("END", f"{today}T23:59:59Z")
cursor = None
stars = 0
while True:
    response = subprocess.check_output([
        "gh", "api", "graphql", "-f", "query=" + query.replace("CURSOR", json.dumps(cursor))
    ])
    user = json.loads(response)["data"]["user"]
    repos = user["repositories"]
    stars += sum(repo["stargazerCount"] for repo in repos["nodes"])
    if not repos["pageInfo"]["hasNextPage"]:
        break
    cursor = repos["pageInfo"]["endCursor"]

calendar = user["contributionsCollection"]["contributionCalendar"]
weeks = [week["contributionDays"] for week in calendar["weeks"]]
days = [day for week in weeks for day in week]
weekly = [sum(day["contributionCount"] for day in week) for week in weeks]
if len(days) < 350 or not sum(weekly) or sum(weekly) != calendar["totalContributions"]:
    raise ValueError("Incomplete calendar")
start, end = [date.fromisoformat(d["date"]).strftime("%d %b %Y") for d in (days[0], days[-1])]
metrics = [
    ("Contributions", sum(weekly)),
    ("Active days", sum(day["contributionCount"] > 0 for day in days)),
    ("Public repos", repos["totalCount"]),
    ("Stars earned", stars),
]
svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 265" width="1000" height="265" font-family="Arial, sans-serif">',
       '<rect width="1000" height="265" rx="20" fill="#0c203b"/>']
for i, (label, value) in enumerate(metrics):
    x = 125 + i * 250
    svg.append(f'<text x="{x}" y="62" fill="#fff" font-size="43" font-weight="bold" text-anchor="middle">{value:,}</text>')
    svg.append(f'<text x="{x}" y="94" fill="#bcd6e5" font-size="22" text-anchor="middle">{label}</text>')
step = 916 / len(weekly)
for i, count in enumerate(weekly):
    height = max(2, round(85 * count / max(weekly)))
    color = "#ffc382" if count == max(weekly) else "#69e0c5"
    svg.append(f'<rect x="{42+i*step:.1f}" y="{203-height}" width="{step-4:.1f}" height="{height}" rx="2" fill="{color}"/>')
svg.extend(['<text x="42" y="240" font-size="20" fill="#bcd6e5">Weekly contributions</text>',
            f'<text x="958" y="240" text-anchor="end" font-size="20" fill="#bcd6e5">{start} – {end}</text>', '</svg>'])
Path("assets/activity.svg").write_text("\n".join(svg) + "\n")
