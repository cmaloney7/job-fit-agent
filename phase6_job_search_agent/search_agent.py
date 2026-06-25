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

from dotenv import load_dotenv, find_dotenv
from tavily import TavilyClient

load_dotenv(find_dotenv())
from anthropic import Anthropic

import criteria
import db

tavily = TavilyClient(api_key=os.environ["TAVILY_API_KEY"])
claude = Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

# Load candidate profile once at startup. Update profile.md to change
# how postings are scored without touching this file.
_PROFILE_PATH = os.path.join(os.path.dirname(__file__), "profile.md")
with open(_PROFILE_PATH) as _f:
    CANDIDATE_PROFILE = _f.read()

SCORING_PROMPT = """You are screening a single job search result for fit against a specific candidate.

=== CANDIDATE PROFILE ===
{profile}

=== HARD FILTERS (score 0 if any of these fail) ===
- Seniority must be within: {seniority}
- Compensation floor: ${comp_floor:,} (score 0 if posted range is clearly below this)
- Location: remote, Seattle WA, or San Diego CA only

=== ADDITIONAL SIGNALS ===
Positive (count in favor): {positives}
Negative (count against): {negatives}

=== JOB SEARCH RESULT TO SCORE ===
Title (as found): {title}
URL: {url}
Posted date: {posted_date}
Snippet: {snippet}

Posting age note: if the posting is older than {max_age_days} days, reduce the
score by 10-15 points — stale postings are likely filled.

Score 0-100 based on how well this specific candidate's background, strengths,
and differentiators match this specific role. A score of 90+ means strong fit
on both hard criteria and candidate story. A score of 70-89 means worth
applying. Below 70 means weak fit or missing info.

Respond with ONLY a JSON object, no other text, no markdown fences:
{{
  "is_job_posting": true or false,
  "title": "cleaned job title or null",
  "company": "company name or null",
  "location": "location as stated or null",
  "comp_text": "comp range if mentioned, else null",
  "comp_type": "FTE or contract or null",
  "summary": "2-3 sentence plain-English summary of the role: what the team does, scope of the position, and one notable detail",
  "score": integer 0-100,
  "reasoning": "one sentence under 25 words explaining the score against this candidate"
}}

If this is not an individual job posting (careers index page, listicle,
aggregator search page), set is_job_posting to false and score to 0."""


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


def is_disqualified(title: str, snippet: str):
    """
    Check title and snippet against HARD_DISQUALIFIERS before spending
    tokens on a Claude scoring call. Returns the matched term if
    disqualified, None if clean.
    """
    combined = f"{title} {snippet}".lower()
    for term in criteria.HARD_DISQUALIFIERS:
        if term in combined:
            return term
    return None


def score_candidate(title, url, snippet, posted_date=None):
    prompt = SCORING_PROMPT.format(
        profile=CANDIDATE_PROFILE,
        seniority=criteria.SENIORITY_RANGE,
        comp_floor=criteria.COMP_FLOOR_USD,
        positives="; ".join(criteria.POSITIVE_SIGNALS),
        negatives="; ".join(criteria.NEGATIVE_SIGNALS),
        title=title,
        url=url,
        posted_date=posted_date or "unknown",
        max_age_days=criteria.MAX_POSTING_AGE_DAYS,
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

                posted_date = r.get("published_date")
                title_str = r.get("title", "")
                snippet_str = r.get("content", "")

                disqualifier = is_disqualified(title_str, snippet_str)
                if disqualifier:
                    print(f"  [skip] hard disqualifier '{disqualifier}': {url[:80]}")
                    db.insert_match(
                        conn, url=url, title=title_str, company=None,
                        location=None, comp_text=None, comp_type=None,
                        posted_date=posted_date, summary=None,
                        score=0, reasoning=f"Hard disqualifier: {disqualifier}",
                    )
                    continue

                scored = score_candidate(
                    title=title_str,
                    url=url,
                    snippet=snippet_str,
                    posted_date=posted_date,
                )
                time.sleep(0.5)  # light rate limiting

                if not scored or not scored.get("is_job_posting"):
                    continue

                if scored["score"] < criteria.SCORE_THRESHOLD:
                    skipped_low_score += 1
                    # still record it so we never re-score this URL
                    db.insert_match(
                        conn, url=url, title=scored.get("title"),
                        company=scored.get("company"), location=scored.get("location"),
                        comp_text=scored.get("comp_text"), comp_type=scored.get("comp_type"),
                        posted_date=posted_date, summary=scored.get("summary"),
                        score=scored["score"], reasoning=scored.get("reasoning"),
                    )
                    continue

                db.insert_match(
                    conn, url=url, title=scored.get("title"),
                    company=scored.get("company"), location=scored.get("location"),
                    comp_text=scored.get("comp_text"), comp_type=scored.get("comp_type"),
                    posted_date=posted_date, summary=scored.get("summary"),
                    score=scored["score"], reasoning=scored.get("reasoning"),
                )
                new_matches += 1
                print(f"  -> MATCH ({scored['score']}): {scored.get('title')} @ {scored.get('company')}")

    print(f"\nDone. New matches: {new_matches} | Already seen: {skipped_seen} | Below threshold: {skipped_low_score}")


if __name__ == "__main__":
    run()