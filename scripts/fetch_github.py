#!/usr/bin/env python3
"""Fetch public GitHub data for the profile cards.

Writes:
  data/contributions.json  the contribution calendar (scraped from the public profile page)
  data/github.json         commits, PRs, issues, stars, repos, followers and language sizes

Uses GITHUB_TOKEN when it is set (the workflow passes the built-in token). Without a
token, or when the API refuses, the stats file is left as it is and the cards fall
back to sample data with a "Sample data" label. Numbers are never invented.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
USER = os.environ.get("GH_PROFILE_USER", CONFIG["username"])
API = "https://api.github.com"
UA = {"User-Agent": "profile-readme-cards/2.0"}


def fetch_days() -> list[dict]:
    res = requests.get(f"https://github.com/users/{USER}/contributions", headers=UA, timeout=30)
    res.raise_for_status()
    soup = BeautifulSoup(res.text, "html.parser")
    days = []
    for cell in soup.select("td.ContributionCalendar-day"):
        date = cell.get("data-date")
        if not date:
            continue
        tip = soup.find("tool-tip", attrs={"for": cell.get("id")}) if cell.get("id") else None
        label = tip.get_text(" ", strip=True) if tip else ""
        match = re.search(r"(\d+)\s+contributions?", label, re.I)
        days.append({"date": date, "count": int(match.group(1)) if match else 0,
                     "level": int(cell.get("data-level") or 0)})
    if not days:
        raise RuntimeError("GitHub contribution calendar was not found")
    return sorted(days, key=lambda d: d["date"])[-371:]


def api(session: requests.Session, path: str, **params):
    res = session.get(f"{API}/{path}", params=params, timeout=30)
    res.raise_for_status()
    return res.json()


def fetch_stats(token: str) -> dict:
    s = requests.Session()
    s.headers.update({**UA, "Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}"})
    user = api(s, f"users/{USER}")
    repos, page = [], 1
    while True:
        batch = api(s, f"users/{USER}/repos", per_page=100, page=page, type="owner")
        repos += batch
        if len(batch) < 100:
            break
        page += 1
    own = [r for r in repos if not r["fork"]]
    languages: dict[str, int] = {}
    for repo in own:
        for lang, size in api(s, f"repos/{USER}/{repo['name']}/languages").items():
            languages[lang] = languages.get(lang, 0) + size
    count = lambda q: api(s, "search/issues", q=q, per_page=1)["total_count"]
    profile_repo = USER.lower()
    public = sorted((r for r in own if r["name"].lower() != profile_repo and not r.get("archived")),
                    key=lambda r: r["pushed_at"], reverse=True)
    repo_list = [{"name": r["name"], "description": r.get("description") or "", "language": r.get("language") or "",
                  "topics": r.get("topics") or [], "stars": r["stargazers_count"], "url": r["html_url"],
                  "created_at": r["created_at"], "pushed_at": r["pushed_at"]} for r in public]
    recent = []
    for repo in public[:6]:
        try:
            for c in api(s, f"repos/{USER}/{repo['name']}/commits", author=USER, per_page=4):
                recent.append({"repo": repo["name"], "sha": c["sha"][:7],
                               "message": c["commit"]["message"].splitlines()[0][:90],
                               "date": c["commit"]["author"]["date"]})
        except requests.HTTPError:  # empty repository
            continue
    recent.sort(key=lambda c: c["date"], reverse=True)
    commits = api(s, "search/commits", q=f"author:{USER}", per_page=1)["total_count"]
    return {
        "user": USER,
        "commits": commits,
        "prs": count(f"author:{USER} type:pr"),
        "issues": count(f"author:{USER} type:issue"),
        "stars": sum(r["stargazers_count"] for r in own),
        "repos": len(own),
        "followers": user.get("followers", 0),
        "languages": dict(sorted(languages.items(), key=lambda kv: -kv[1])),
        "repo_list": repo_list,
        "recent_commits": recent[:6],
        "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }


PORTFOLIO = CONFIG.get("portfolio_repo", "")  # "owner/repo" whose projects the README mirrors


def sync_portfolio() -> None:
    """Mirror the projects shown on the portfolio: titles, texts, technologies, links and screenshots.

    Reads src/constants/index.js (PROJECTS_META, PROJECT_IMAGES) and src/locales/en/translation.json
    from the portfolio repository, so a project added there shows up here on the next run.
    """
    if not PORTFOLIO:
        return
    from io import BytesIO
    from PIL import Image

    raw = f"https://raw.githubusercontent.com/{PORTFOLIO}/HEAD/"
    js = requests.get(raw + "src/constants/index.js", headers=UA, timeout=30)
    tr = requests.get(raw + "src/locales/en/translation.json", headers=UA, timeout=30)
    js.raise_for_status()
    tr.raise_for_status()
    texts = json.loads(tr.content.decode("utf-8-sig"))["projects"]["items"]
    images = dict(re.findall(r'(\w+):\s*"(https://[^"]+\.(?:jpe?g|png|webp))"', js.text))
    meta = js.text[js.text.index("PROJECTS_META"):]
    meta = meta[:meta.index("];")]
    out_dir = ROOT / "data" / "portfolio"
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.jpg"):
        old.unlink()
    projects = []
    for i, block in enumerate(re.findall(r"\{(.*?)\}", meta, re.S)):
        key = re.search(r"image:\s*PROJECT_IMAGES\.(\w+)", block)
        link = re.search(r'link:\s*"([^"]+)"', block)
        preview = re.search(r'previewLink:\s*"([^"]+)"', block)
        tech = re.findall(r'"([^"]+)"', (re.search(r"technologies:\s*\[(.*?)\]", block, re.S) or [None, ""])[1] or "")
        text = texts[i] if i < len(texts) else {}
        item = {"name": text.get("title", f"Project {i + 1}"), "points": text.get("description", []),
                "tags": tech, "url": link.group(1) if link else "", "preview": preview.group(1) if preview else "",
                "image": ""}
        if key and key.group(1) in images:
            try:
                res = requests.get(images[key.group(1)], headers=UA, timeout=60)
                res.raise_for_status()
                img = Image.open(BytesIO(res.content)).convert("RGB")
                img.thumbnail((900, 900))
                name = f"project-{i + 1}.jpg"
                img.save(out_dir / name, quality=72)
                item["image"] = name
            except Exception as err:
                print(f"screenshot {i + 1} unavailable: {err}")
        projects.append(item)
    (ROOT / "data" / "portfolio.json").write_text(json.dumps({"source": PORTFOLIO, "projects": projects}, indent=2,
                                                             ensure_ascii=False), encoding="utf-8")
    print(f"portfolio: {len(projects)} projects synced from {PORTFOLIO}")


def main() -> None:
    data = ROOT / "data"
    data.mkdir(exist_ok=True)
    try:
        sync_portfolio()
    except Exception as err:  # keep the last synced copy
        print(f"portfolio sync unavailable: {err}")
    try:
        days = fetch_days()
        (data / "contributions.json").write_text(json.dumps({"user": USER, "days": days}, indent=2), encoding="utf-8")
        print(f"contributions: {sum(d['count'] for d in days)} in {len(days)} days")
    except Exception as err:  # keep the last good calendar
        print(f"contribution calendar unavailable: {err}")
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        print("No GITHUB_TOKEN: stats not refreshed, cards use the last data or sample data.")
        return
    try:
        stats = fetch_stats(token)
    except Exception as err:
        print(f"GitHub API unavailable, stats not refreshed: {err}")
        return
    (data / "github.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print(f"stats: {stats['commits']} commits, {stats['repos']} repos")


if __name__ == "__main__":
    sys.exit(main())
