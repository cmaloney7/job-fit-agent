# Phase 6 -- Autonomous Job Search Agent

Runs 2x/day via GitHub Actions (6am and 6pm Pacific). Queries Tavily for job postings, scores each
new result with Claude against defined fit criteria, deduplicates via SQLite,
and publishes a static HTML dashboard via GitHub Pages.

No server. No notifications. Check the dashboard when you want to.

---

## How it works

1. `search_agent.py` builds title x location query combinations from `criteria.py`
2. Each query hits the Tavily Search API (AI-native, pre-cleaned content)
3. New URLs are scored by Claude against seniority, comp floor, and signal lists
4. Results at or above `SCORE_THRESHOLD` (default 70) are stored in `matches.db`
5. `render_dashboard.py` reads the store and writes `docs/index.html`
6. GitHub Actions commits the updated db and dashboard back to the repo
7. GitHub Pages serves `docs/index.html` as a public URL

---

## Setup

### 1. Add repo secrets

Settings > Secrets and variables > Actions > New repository secret:

- `TAVILY_API_KEY` -- get a free key at tavily.com (1,000 searches/month free)
- `ANTHROPIC_API_KEY` -- your Anthropic API key

### 2. Enable GitHub Pages

Settings > Pages > Source: Deploy from branch > Branch: `main`, folder: `/docs`

The dashboard URL will be: `https://<your-username>.github.io/<repo-name>/`

### 3. Trigger a manual run

Actions tab > "Job search agent" > "Run workflow"

Verify it completes and commits `matches.db` and `docs/index.html` back to main.

---

## Local development

```bash
pip install tavily-python anthropic

cd phase6_job_search_agent

# Verify imports
python -c "import criteria; import db; print('imports ok')"

# Verify db
python -c "
from db import get_conn, all_matches
with get_conn('test.db') as c:
    print('db ok', all_matches(c))
"

# Full live run (requires API keys)
export TAVILY_API_KEY=your_key
export ANTHROPIC_API_KEY=your_key
python search_agent.py
python render_dashboard.py
open docs/index.html
```

---

## Tuning search criteria

Edit `criteria.py` only. Nothing else needs to change when you:

- Add or remove target titles
- Adjust locations
- Change the comp floor
- Update positive/negative signals
- Raise or lower `SCORE_THRESHOLD`

---

## Cost estimate

Each GitHub Actions run fires 27 queries (9 titles x 3 locations), scoring up
to 5 results each. Most results are already seen by the second or third day.

Approximate steady-state per month:
- Tavily: ~1,600 searches/month (27 queries x 2 runs/day x 30 days). Exceeds
  the 1,000/month free tier; Starter plan at $20/month covers it.
- Anthropic: ~330 Claude scoring calls at ~300 tokens each = ~100K tokens
  (roughly $0.10--$0.30/month at Sonnet rates)

Total cost: under $1/month once the dedup store is populated.

---

## Design decisions

**Tavily over Serper:** Tavily returns pre-cleaned, LLM-optimized content.
Serper returns raw HTML that needs parsing. The Tavily snippet goes directly
into the scoring prompt with no preprocessing.

**SQLite over a vector database:** URL-hash dedup is a key lookup. A vector
database adds complexity with no benefit here.

**Dashboard over notifications:** Pull model -- check it when you want to,
no noise when you don't.

**GitHub Pages over a server:** Static HTML committed to the repo. Zero
infrastructure, zero cost, survives indefinitely.

---

## Interview talking points

- Every eval failure in Phase 3 traced back to ground truth problems, not
  model problems -- the same principle applies here: the scoring prompt is
  the ground truth, and tuning `criteria.py` is how you improve recall.
- The dedup store means each URL is scored exactly once, so the agent's cost
  drops toward zero as the search space is exhausted.
- Tavily was chosen specifically because it produces LLM-ready content, not
  raw HTML -- this is what "AI-native tooling" means in practice.
