#!/usr/bin/env python3
"""Refresh profile statistics from GitHub using the locally authenticated gh CLI."""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import time
from datetime import date, datetime, timezone
from pathlib import Path


CALENDAR_QUERY = """
query($login: String!, $start: DateTime!, $end: DateTime!) {
  user(login: $login) {
    id
    contributionsCollection(from: $start, to: $end) {
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""

REPOSITORIES_QUERY = """
query($owner: ID!, $after: String, $start: GitTimestamp!, $end: GitTimestamp!) {
  node(id: $owner) {
    ... on User {
      repositories(first: 50, after: $after, visibility: PUBLIC, isFork: false,
                   ownerAffiliations: [OWNER], orderBy: {field: CREATED_AT, direction: ASC}) {
        totalCount
        pageInfo { hasNextPage endCursor }
        nodes {
          id
          primaryLanguage { name }
          defaultBranchRef {
            target {
              ... on Commit {
                history(first: 1, since: $start, until: $end, author: {id: $owner}) {
                  totalCount
                }
              }
            }
          }
        }
      }
    }
  }
}
"""


def graphql(query: str, variables: dict) -> dict:
    payload = json.dumps({"query": query, "variables": variables})
    for attempt in range(3):
        try:
            result = subprocess.run(
                ["gh", "api", "graphql", "--input", "-"],
                input=payload, text=True, capture_output=True, timeout=45,
            )
        except subprocess.TimeoutExpired:
            if attempt == 2:
                raise RuntimeError("Timed out calling the GitHub GraphQL API") from None
        else:
            if result.returncode == 0:
                response = json.loads(result.stdout)
                if response.get("errors"):
                    raise RuntimeError(f"GitHub GraphQL errors: {response['errors']}")
                return response["data"]
            error = result.stderr.strip()
            transient = any(code in error for code in ("HTTP 502", "HTTP 503", "HTTP 504"))
            if not transient or attempt == 2:
                raise RuntimeError(f"GitHub GraphQL request failed: {error}")
        time.sleep(2**attempt)


def monthly_counts(calendar: dict, start: date, end: date) -> list[dict]:
    # Validate coverage so missing days cannot silently turn into zeroes in the chart.
    days = {}
    for week in calendar["weeks"]:
        for entry in week["contributionDays"]:
            day = date.fromisoformat(entry["date"])
            count = entry["contributionCount"]
            if day in days or not isinstance(count, int) or count < 0:
                raise ValueError(f"Invalid GitHub contribution count for {day}")
            days[day] = count
    if (len(days) != (end - start).days + 1 or min(days, default=None) != start
            or max(days, default=None) != end or sum(days.values()) != calendar["totalContributions"]):
        raise ValueError("GitHub returned an incomplete year-to-date contribution calendar")

    months = {}
    for day, count in sorted(days.items()):
        key = day.strftime("%Y-%m")
        month = months.setdefault(key, {"month": key, "count": 0, "active_days": 0})
        month["count"] += count
        month["active_days"] += int(count > 0)
    return list(months.values())


def language_counts(owner: str, start: str, end: str) -> list[dict]:
    after = None
    seen = set()
    rows = {}
    expected = None
    while True:
        data = graphql(REPOSITORIES_QUERY, {"owner": owner, "start": start, "end": end, "after": after})
        page = data["node"]["repositories"]
        if expected is None:
            expected = page["totalCount"]
        if expected != page["totalCount"]:
            raise ValueError("The repository list changed during pagination")

        for repo in page["nodes"]:
            if not repo or repo["id"] in seen:
                raise ValueError("GitHub returned a missing or duplicate repository")
            seen.add(repo["id"])
            language = repo["primaryLanguage"]
            name = language["name"] if language else "No primary language"
            ref = repo["defaultBranchRef"]
            commits = ref["target"]["history"]["totalCount"] if ref else 0
            if not isinstance(commits, int) or commits < 0:
                raise ValueError("GitHub returned an invalid default-branch commit count")
            row = rows.setdefault(name, {"name": name, "repositories": 0, "commits": 0})
            row["repositories"] += 1
            row["commits"] += commits

        info = page["pageInfo"]
        if not info["hasNextPage"]:
            break
        if not page["nodes"] or not info["endCursor"] or info["endCursor"] == after or len(seen) >= expected:
            raise ValueError("GitHub returned invalid repository pagination metadata")
        after = info["endCursor"]
    if len(seen) != expected:
        raise ValueError("GitHub returned an incomplete public repository list")

    return list(rows.values())


def load_stats(login: str, as_of: datetime) -> tuple[list[dict], list[dict]]:
    """Return this UTC year's monthly contributions and owned public non-fork repositories by language."""
    if as_of.utcoffset() is None:
        raise ValueError("as_of must specify a time zone")
    end = as_of.astimezone(timezone.utc)
    start = datetime(end.year, 1, 1, tzinfo=timezone.utc)
    start_iso = start.isoformat(timespec="seconds")
    end_iso = end.isoformat(timespec="seconds")
    user = graphql(CALENDAR_QUERY, {"login": login, "start": start_iso, "end": end_iso})["user"]
    if user is None:
        raise ValueError(f"GitHub user {login!r} was not found")
    months = monthly_counts(user["contributionsCollection"]["contributionCalendar"], start.date(), end.date())
    return months, language_counts(user["id"], start_iso, end_iso)


def main() -> None:
    from render_profile_stats import render_stats

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("login", help="GitHub profile username")
    login = parser.parse_args().login
    as_of = datetime.now(timezone.utc)
    months, rows = load_stats(login, as_of)
    assets = Path(__file__).resolve().parents[1] / "assets"
    charts = {}
    for layout in ("desktop", "mobile"):
        charts[f"github-stats-{layout}.svg"] = render_stats(login, as_of.date(), months, rows, mobile=(layout == "mobile"))

    # Stage both complete files before replacing either checked-in asset.
    with tempfile.TemporaryDirectory(dir=assets) as temp_dir:
        staging = Path(temp_dir)
        for filename, chart in charts.items():
            (staging / filename).write_bytes(chart)
        for filename in charts:
            (staging / filename).replace(assets / filename)


if __name__ == "__main__":
    main()
