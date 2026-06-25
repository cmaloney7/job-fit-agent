# CLAUDE.md — job-fit-agent project context

This file is auto-loaded by Claude Code. Read it fully before doing anything.
It captures the full context of a claude.ai session that designed Phase 6.

---

## Who this is for

Corey Molloy — QA/Quality Engineering leader, active job search.
This repo (`job-fit-agent`) is a portfolio project built independently,
not Vivacity work. It demonstrates AI-native QA engineering skills across
six phases. Do not attribute LangChain or Phase 5 work to Vivacity.

---

## What job-fit-agent is

A five-phase (soon six-phase) personal AI project that:
1. Analyzes job descriptions against a candidate profile using the Anthropic API
2. Runs a pytest eval framework for non-deterministic LLM outputs (property-based assertions, labeled ground truth dataset)
3. Provides a Flask UI with 16 Playwright E2E tests using the Page Object pattern
4. Has GitHub Actions CI/CD with branch protection and cost-gated eval jobs
5. Has a LangChain multi-tool agent with autonomous tool orchestration and cross-call caching

Key interview insight from this project: every eval failure traced back to
ground truth problems, not model problems — this is a core talking point.

---

## Phase 6 — what we designed in the prior session

An autonomous job search agent that:
- Runs 3x/day via GitHub Actions cron (6am, 12pm, 6pm Pacific approx)
- Queries Tavily Search API (AI-native, LLM-optimized results, free tier = 1,000 searches/month)
- Scores each new posting with Claude against defined fit criteria
- Deduplicates via SQLite (each URL scored exactly once, ever)
- Renders a static HTML dashboard committed back to the repo
- Published via GitHub Pages on the `/docs` folder — no server, no notifications

Design decisions made:
- Tavily chosen over Serper because it returns pre-cleaned content ready for LLM scoring, not raw HTML to parse
- No Slack/email notifications — just a dashboard to check when wanted
- Broad discovery (new titles/companies), not just monitoring known targets
- Lives inside job-fit-agent repo as `phase6_job_search_agent/` subfolder

---

## Files already scaffolded — copy these into the repo

All six files are ready. Drop them in as a `phase6_job_search_agent/` folder
at the repo root, and add the GitHub Actions workflow at the right path.

### File 1: `phase6_job_search_agent/criteria.py`
The only file meant for regular editing. Tune titles, locations, comp floor,
and signal lists as the job search evolves.

```python
"""
Phase 6 search criteria. Edit this file as your target list shifts —
nothing else in the pipeline needs to change.
"""

TITLES = [
    "QA Engineering Manager",
    "Manager Quality Engineering",
    "Senior Manager Test Engineering",
    "Manager Engineering QA",
    "Director of Quality Engineering",
    "Head of QA",
    "QA Engineer III",
    "Senior QA Engineer",
    "Staff QA Automation Engineer",
]

QUERY_SUFFIX = "job careers remote"

LOCATIONS = [
    "Remote",
    "Charleston, SC",
    "San Diego CA",
]

COMP_FLOOR_USD = 160_000
SENIORITY_RANGE = "QA Engineer III through Director, Quality/Test Engineering"
MUST_BE_REMOTE_OR_WEST_COAST = True

POSITIVE_SIGNALS = [
    "greenfield QA function or team build-out",
    "AI-native or AI-enabled testing tooling",
    "regulated industry experience relevant (healthcare, finance, travel)",
    "people leadership or technical lead scope",
]

NEGATIVE_SIGNALS = [
    "pure manual QA execution role with no automation component",
    "requires on-site presence outside Seattle/Charleston/San Diego with no remote option",
    "comp below floor based on posted range",
]

SCORE_THRESHOLD = 70
```

### File 2: `phase6_job_search_agent/db.py`
SQLite dedup store. One row per URL, keyed by SHA-256 hash of the URL.
Never re-scores a posting once seen.

```python
"""
Lightweight SQLite store. One table, dedup'd by URL hash, so reruns never
re-score or re-list the same posting.
"""

import sqlite3
import hashlib
from contextlib import contextmanager

DB_PATH = "matches.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS matches (
    url_hash TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    title TEXT,
    company TEXT,
    location TEXT,
    comp_text TEXT,
    score INTEGER,
    reasoning TEXT,
    found_at TEXT DEFAULT (datetime('now')),
    status TEXT DEFAULT 'new'
);
"""


@contextmanager
def get_conn(db_path: str = DB_PATH):
    conn = sqlite3.connect(db_path)
    conn.execute(SCHEMA)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def url_hash(url: str) -> str:
    return hashlib.sha256(url.strip().lower().encode()).hexdigest()


def already_seen(conn, url: str) -> bool:
    cur = conn.execute(
        "SELECT 1 FROM matches WHERE url_hash = ?", (url_hash(url),)
    )
    return cur.fetchone() is not None


def insert_match(conn, *, url, title, company, location, comp_text, score, reasoning):
    conn.execute(
        """INSERT OR IGNORE INTO matches
           (url_hash, url, title, company, location, comp_text, score, reasoning)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (url_hash(url), url, title, company, location, comp_text, score, reasoning),
    )


def all_matches(conn, order_by: str = "score DESC, found_at DESC"):
    cur = conn.execute(f"SELECT * FROM matches ORDER BY {order_by}")
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]
```

### File 3: `phase6_job_search_agent/search_agent.py`
Main orchestrator. Builds queries, hits Tavily, skips seen URLs,
scores new ones with Claude, stores results.

```python
"""
Phase 6: autonomous job search agent.

Flow per run:
  1. Build search queries from criteria.py (title x location combos)
  2. Tavily search each query
  3. Skip URLs already in the dedup store
  4. Score remaining candidates with Claude against your fit criteria
  5. Store anything at or above SCORE_THRESHOLD

Run manually:  python search_agent.py
Run in CI:     see .github/workflows/job_search_agent.yml

Required env vars: TAVILY_API_KEY, ANTHROPIC_API_KEY
"""

import os
import json
import time

from tavily import TavilyClient
from anthropic import Anthropic

import criteria
import db

tavily = TavilyClient(api_key=os.environ["TAVILY_API_KEY"])
claude = Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

SCORING_PROMPT = """You are screening a single job search result for fit against a candidate profile.

Candidate profile:
- Seniority range: {seniority}
- Compensation floor: ${comp_floor:,}
- Location requirement: remote or based in Seattle WA / San Diego CA
- Positive signals (count in favor): {positives}
- Negative signals (count against): {negatives}

Search result:
Title (as found): {title}
URL: {url}
Snippet: {snippet}

Respond with ONLY a JSON object, no other text, no markdown fences:
{{
  "is_job_posting": true or false,
  "title": "cleaned job title or null",
  "company": "company name or null",
  "location": "location as stated or null",
  "comp_text": "comp range if mentioned, else null",
  "score": integer 0-100,
  "reasoning": "one sentence, under 25 words"
}}

If this is not an actual individual job posting (e.g. it's a company careers
page index, a listicle, an aggregator search page), set is_job_posting to
false and score to 0."""


def build_queries():
    queries = []
    for title in criteria.TITLES:
        for location in criteria.LOCATIONS:
            queries.append(f"{title} {location} {criteria.QUERY_SUFFIX}")
    return queries


def search(query: str, max_results: int = 5):
    try:
        result = tavily.search(query=query, search_depth="basic", max_results=max_results)
        return result.get("results", [])
    except Exception as e:
        print(f"  [search error] {query}: {e}")
        return []


def score_candidate(title, url, snippet):
    prompt = SCORING_PROMPT.format(
        seniority=criteria.SENIORITY_RANGE,
        comp_floor=criteria.COMP_FLOOR_USD,
        positives="; ".join(criteria.POSITIVE_SIGNALS),
        negatives="; ".join(criteria.NEGATIVE_SIGNALS),
        title=title,
        url=url,
        snippet=snippet[:1000],
    )
    response = claude.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=300,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = response.content[0].text.strip()
    raw = raw.replace("```json", "").replace("```", "").strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        print(f"  [parse error] could not parse model output for {url}")
        return None


def run():
    queries = build_queries()
    print(f"Running {len(queries)} search queries...")

    new_matches = 0
    skipped_seen = 0
    skipped_low_score = 0

    with db.get_conn() as conn:
        for i, query in enumerate(queries, 1):
            print(f"[{i}/{len(queries)}] {query}")
            results = search(query)

            for r in results:
                url = r.get("url", "")
                if not url or db.already_seen(conn, url):
                    skipped_seen += 1
                    continue

                scored = score_candidate(
                    title=r.get("title", ""),
                    url=url,
                    snippet=r.get("content", ""),
                )
                time.sleep(0.5)

                if not scored or not scored.get("is_job_posting"):
                    continue

                if scored["score"] < criteria.SCORE_THRESHOLD:
                    skipped_low_score += 1
                    db.insert_match(
                        conn, url=url, title=scored.get("title"),
                        company=scored.get("company"), location=scored.get("location"),
                        comp_text=scored.get("comp_text"), score=scored["score"],
                        reasoning=scored.get("reasoning"),
                    )
                    continue

                db.insert_match(
                    conn, url=url, title=scored.get("title"),
                    company=scored.get("company"), location=scored.get("location"),
                    comp_text=scored.get("comp_text"), score=scored["score"],
                    reasoning=scored.get("reasoning"),
                )
                new_matches += 1
                print(f"  -> MATCH ({scored['score']}): {scored.get('title')} @ {scored.get('company')}")

    print(f"\nDone. New matches: {new_matches} | Already seen: {skipped_seen} | Below threshold: {skipped_low_score}")


if __name__ == "__main__":
    run()
```

### File 4: `phase6_job_search_agent/render_dashboard.py`
Reads matches.db, writes docs/index.html. GitHub Pages serves this file.

```python
"""
Renders matches.db into a static dashboard at docs/index.html.
No server needed — enable GitHub Pages on the /docs folder.
"""

import html
from datetime import datetime, timezone

import db

OUTPUT_PATH = "docs/index.html"
DISPLAY_THRESHOLD = 70

PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Job search agent — dashboard</title>
<style>
  body {{ font-family: -apple-system, sans-serif; max-width: 960px; margin: 40px auto; padding: 0 20px; color: #222; }}
  h1 {{ font-size: 20px; font-weight: 500; }}
  .meta {{ color: #666; font-size: 13px; margin-bottom: 24px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
  th, td {{ text-align: left; padding: 10px 12px; border-bottom: 1px solid #e5e5e5; vertical-align: top; }}
  th {{ color: #666; font-weight: 500; font-size: 12px; text-transform: uppercase; }}
  .score {{ font-weight: 600; }}
  .score-high {{ color: #0f6e56; }}
  .score-mid {{ color: #854f0b; }}
  a {{ color: #185fa5; text-decoration: none; }}
  a:hover {{ text-decoration: underline; }}
  .empty {{ color: #888; padding: 40px 0; text-align: center; }}
</style>
</head>
<body>
  <h1>Job search agent — matches</h1>
  <div class="meta">Last updated {updated_at} UTC &middot; {count} matches at or above {threshold}</div>
  {body}
</body>
</html>
"""

ROW_TEMPLATE = """<tr>
  <td class="score {score_class}">{score}</td>
  <td><a href="{url}" target="_blank">{title}</a></td>
  <td>{company}</td>
  <td>{location}</td>
  <td>{comp_text}</td>
  <td>{reasoning}</td>
  <td>{found_at}</td>
</tr>"""


def score_class(score):
    return "score-high" if score >= 85 else "score-mid"


def render():
    with db.get_conn() as conn:
        matches = [m for m in db.all_matches(conn) if (m["score"] or 0) >= DISPLAY_THRESHOLD]

    if matches:
        rows = "\n".join(
            ROW_TEMPLATE.format(
                score=m["score"],
                score_class=score_class(m["score"]),
                url=html.escape(m["url"]),
                title=html.escape(m["title"] or "Untitled"),
                company=html.escape(m["company"] or "?"),
                location=html.escape(m["location"] or "?"),
                comp_text=html.escape(m["comp_text"] or "—"),
                reasoning=html.escape(m["reasoning"] or ""),
                found_at=m["found_at"],
            )
            for m in matches
        )
        body = f"""<table>
  <tr><th>Score</th><th>Title</th><th>Company</th><th>Location</th><th>Comp</th><th>Why</th><th>Found</th></tr>
  {rows}
</table>"""
    else:
        body = '<div class="empty">No matches yet — check back after the next scheduled run.</div>'

    page = PAGE_TEMPLATE.format(
        updated_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
        count=len(matches),
        threshold=DISPLAY_THRESHOLD,
        body=body,
    )

    with open(OUTPUT_PATH, "w") as f:
        f.write(page)

    print(f"Wrote {OUTPUT_PATH} ({len(matches)} matches shown)")


if __name__ == "__main__":
    render()
```

### File 5: `.github/workflows/job_search_agent.yml`
Cron runs 3x/day. Commits dashboard and store back to the repo automatically.

```yaml
name: Job search agent

on:
  schedule:
    - cron: "0 14 * * *"
    - cron: "0 20 * * *"
    - cron: "0 2 * * *"
  workflow_dispatch: {}

permissions:
  contents: write

jobs:
  search:
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: phase6_job_search_agent
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"

      - name: Install dependencies
        run: pip install tavily-python anthropic

      - name: Run search agent
        env:
          TAVILY_API_KEY: ${{ secrets.TAVILY_API_KEY }}
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
        run: python search_agent.py

      - name: Render dashboard
        run: python render_dashboard.py

      - name: Commit updated dashboard and store
        run: |
          git config user.name "job-search-agent"
          git config user.email "actions@github.com"
          git add matches.db docs/index.html
          git diff --cached --quiet || git commit -m "Agent run: $(date -u +'%Y-%m-%d %H:%M UTC')"
          git push
```

### File 6: `phase6_job_search_agent/README.md`
Full setup instructions including GitHub Pages config, secrets setup,
cost estimate, and interview story guidance. Already written — see
the downloaded files from the prior claude.ai session.

---

## Implementation tasks for Claude Code

Work through these in order. Confirm each step before moving to the next.

### `criteria.py` must also include `HARD_DISQUALIFIERS` and `MAX_POSTING_AGE_DAYS`

`HARD_DISQUALIFIERS` is a list of lowercase strings checked against title +
snippet before any Claude scoring call. No API spend on known hard-nos.
Add new terms here as the search surfaces noise — medical device is the
primary San Diego false-positive pattern.

```python
MAX_POSTING_AGE_DAYS = 30  # score penalty applied by Claude for stale postings

HARD_DISQUALIFIERS = [
    # Medical device / regulated hardware (dense San Diego medtech cluster)
    "medical device", "medtech", " fda ", "21 cfr", "iec 62304", "510(k)",
    "in vitro", "in-vitro", "diagnostic device", "implantable",
    "clinical trial", "life science", "life sciences",
    "pharmaceutical", "biotech", "biomed", "biomedical",
    # ERP gaps (Lennar process surfaced these)
    "oracle jd edwards", "jd edwards", "hyperion epm", "sap testing", "epicor",
    # Hardware / embedded as primary domain
    "embedded systems testing", "firmware testing", "iot testing",
    "hardware-in-the-loop", "hil testing", "in-vehicle testing",
    "automotive testing", "vxworks", "rtos",
    # Explicit location exclusions
    "on-site only", "no remote work", "must be local to",
]
```
```
phase6_job_search_agent/
  criteria.py          ← hard filters: titles, comp floor, location
  profile.md           ← candidate profile injected into scoring prompt
  db.py
  search_agent.py      ← reads profile.md at startup, injects into prompt
  render_dashboard.py
  docs/
    .gitkeep
  README.md
.github/
  workflows/
    job_search_agent.yml   ← add to existing workflows folder
```

Note: profile.md is the key addition beyond criteria.py. The scoring prompt
now injects the full candidate background so Claude scores postings against
Corey's actual story (Alaska Airlines, Vivacity build-out, AI tooling stack)
rather than generic signals. Update profile.md as the search evolves.

### Step 2 — Install and verify dependencies locally
```bash
pip install tavily-python anthropic
python -c "from tavily import TavilyClient; print('tavily ok')"
python -c "from anthropic import Anthropic; print('anthropic ok')"
```

### Step 3 — Dry run locally (no API keys needed yet)
```bash
cd phase6_job_search_agent
python -c "import criteria; import db; print('imports ok')"
python -c "from db import get_conn, all_matches
with get_conn('test.db') as c:
    print('db ok', all_matches(c))"
```

### Step 4 — Add a .gitignore entry
Add `matches.db` to `.gitignore` during local dev only.
Remove it when ready to commit the store for GitHub Pages to read it.

### Step 5 — First live run
```bash
export TAVILY_API_KEY=your_key_here
export ANTHROPIC_API_KEY=your_key_here
python search_agent.py
python render_dashboard.py
open docs/index.html
```

### Step 6 — Add GitHub repo secrets
In GitHub: Settings → Secrets and variables → Actions:
- `TAVILY_API_KEY`
- `ANTHROPIC_API_KEY`

### Step 7 — Enable GitHub Pages
Settings → Pages → Source: Deploy from branch → Branch: main, folder: /docs

### Step 8 — Trigger a manual Actions run
Actions tab → "Job search agent" → "Run workflow" → verify it completes
and commits back to the repo.

---

## Corey's preferences (apply to all writing and code comments)

- No em dashes in comments or docs
- Short direct sentences
- Specific outcomes over vague descriptions
- Name trade-offs honestly, don't oversell

---

## Current active interview loop (do not discuss or surface unless asked)

Corey is mid-process at ExtraHop, Skool, Deepgram, ICW Group, Storable,
and WSDOT. This project (job-fit-agent) is his portfolio anchor, not a
work deliverable.

---

## What NOT to do

- Do not attribute job-fit-agent phases to Vivacity Tech work
- Do not add LangChain to anything outside Phase 5
- Do not suggest email or Slack notifications — dashboard only was decided
- Do not change the SQLite approach to a vector database or external service
- Do not restructure existing phases 1-5