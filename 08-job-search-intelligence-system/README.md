# Case Study: Job Search Intelligence System
**Domain:** Applied Data Modeling & Decision-Support Engineering
**Status:** Working system, in daily use during an active job search. **Code not yet published** (see below).

![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-blue?style=for-the-badge&logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=for-the-badge&logo=docker&logoColor=white)
![Node.js](https://img.shields.io/badge/Node.js-Document_Generation-339933?style=for-the-badge&logo=node.js&logoColor=white)

---

## What This Is

A relational system that screens job postings, measures the gap between what employers
ask for and what a résumé actually claims, and generates a tailored, ATS-compliant
document — with a verification layer that structurally prevents unverified claims from
reaching an employer.

It is not a demo. It runs against real postings, produced the résumés used in live
applications, and has caught real errors in my own materials.

## The Problem

Tailoring a résumé is a matching problem, and doing it by hand fails in three ways:

1. **No memory.** Each application re-derives the same keyword analysis from scratch.
2. **No constraint.** Nothing prevents applying to roles that were never viable, which
   burns the scarcest resource in a job search — energy.
3. **No integrity check.** Nothing stops a claim that sounds true from becoming a claim
   you can't defend in an interview.

The third one is the interesting problem, and most job-search tooling ignores it entirely.

---

## Architecture Decisions

### 1. A pass/fail gate before any tailoring effort

Most tools filter postings *after* you've engaged with them. This system inverts the
order: a posting must clear an accommodations-and-fit gate before it receives any
tailoring work at all.

```
find → GATE → if PASS, tailor → assemble packet
```

Verdicts are `PASS`, `PASS_WARN`, `FAIL`, and — critically — `UNSCREENED`.
**`UNSCREENED` is not `PASS`.** Absence of a recorded failure is not permission. A
posting you've never assessed is refused the same as one that failed.

Criteria live in a `gate_criteria` table rather than in query logic, so new
deal-breakers are added as rows, not code changes.

### 2. Skill-to-pathway mapping as a junction table, not a column

The first design proposed `ALTER TABLE skills ADD COLUMN pathway_tag`. That was wrong,
and the reason is worth recording: a single column forces a 1:1 skill→career-track
relationship, but the real data is many-to-many. SQL is relevant to data, analyst, *and*
annotation tracks. Excel spans four.

A column would have destroyed exactly the information needed to answer *"which skills
pay rent across multiple career tracks?"* — the question that drives how a single
LinkedIn profile serves several lanes at once. The junction table makes that query
expressible; a column makes it impossible.

### 3. A verification layer that blocks claims structurally

Every résumé bullet carries `verified`, `metric_present`, and `retired` flags. The
`v_eligible_bullets` view will not surface a bullet carrying a metric unless that metric
is verified.

This is not a style preference. In building it I found that a claim in my own materials —
"$1M+ in documented cost savings" — was inaccurate: the savings were *projected* for a
fiscal year, and the recommendations were never implemented. The corrected claim
("identified $1,001,000 in projected savings, FY2019") is true, defensible, and would have
survived an interview question the original would not have.

The system now enforces that class of correction rather than relying on memory.

---

## Data Model

Twelve tables, four analytical views.

| Object | Purpose |
| :--- | :--- |
| `job_postings` | Ingested postings; raw description text preserved for re-extraction |
| `skills` | Curated keyword dictionary with category |
| `posting_skills` | Junction with `frequency_count` as an importance proxy |
| `career_types` | Career-track lanes with `tag` and strategic `lane` (target vs. income) |
| `skill_pathways` | Skill↔lane junction with `is_core` flag |
| `resume_templates` / `resume_skills` | What each résumé version claims |
| `resume_bullets` / `bullet_pathways` | Bullet bank with verification flags |
| `gate_criteria` / `posting_gate_flags` / `posting_gate_status` | The screening layer |
| `v_resume_keyword_gaps` | Core view: JD demand minus résumé claims, by lane |
| `v_gate_verdict` | Screening verdict per posting |
| `v_eligible_bullets` | Verification-filtered bullet pool |
| `v_lane_coverage_check` | Diagnostic for empty-result debugging |

Three sequential migrations, each idempotent and transactional.

## The Query That Justifies the System

```sql
-- Skills the market asks for in my target lane that my résumé does not claim,
-- weighted by how heavily employers lean on each.
SELECT missing_keyword, keyword_category,
       COUNT(DISTINCT job_posting_id) AS jobs_asking_for_it,
       SUM(keyword_importance)        AS total_mentions
FROM v_resume_keyword_gaps
WHERE resume_name = :resume_name
GROUP BY missing_keyword, keyword_category
ORDER BY total_mentions DESC, jobs_asking_for_it DESC
LIMIT 15;
```

The inverse query matters just as much: claimed skills that *no* posting in the target
lane asks for are slots being paid for without return. Cutting is harder than adding, and
data makes it easier.

## Generation Pipeline

`tailor.mjs` takes a job file and emits a formatted document plus a tailoring report:

- **Refuses** any posting without a gate verdict (exit code 2)
- Ranks bullets by JD keyword overlap, capped per role
- Selects framing per posting (experience-level language matched to the stated band)
- Strips markup and ATS-hostile characters from every text run
- Reports matched keywords, gaps, selected bullets with scores, and warnings

Job descriptions live in plain `.txt` files, never in SQL — an apostrophe in pasted JD
text aborts a transaction and takes down an entire batch load. Text is passed as a bound
parameter instead.

## Planned Repository Structure

The code is not in this repository yet. It will be added after personal data (my own resume content and application history) is separated from the schema and queries. Planned layout:


```
migrations/      three sequential schema migrations
queries/         seven analytical queries (gap analysis, coverage, tailoring plan)
jobs/            job descriptions as plain text
tailor.mjs       document generation pipeline
load_jobs.py     parameterized posting loader
experiments/     see note below
```

## A Note on `experiments/`

The `experiments/` folder contains **reference snippets, not production code**: tsvector
full-text search, pgvector similarity, PostGIS proximity queries, and table partitioning
patterns. These are study exercises written while evaluating whether semantic search
would improve matching over the dictionary-based approach.

They are not wired into the system, the tables they reference do not exist in the schema,
and no relevance benchmark has been run. **Dictionary-based extraction is what actually
runs** — chosen deliberately: at this data volume it's fully auditable, and I can explain
every match it makes. Semantic search remains an open question, not a shipped feature.

## Honest Limitations

- Single-user, localhost, no auth. Not a product.
- Extraction is dictionary-based and only as good as dictionary curation. This has been
  the system's recurring weak point: three times, low match scores turned out to be
  missing vocabulary rather than genuine gaps.
- Bullet ranking is keyword-greedy; a human still reviews the top selections.
- `frequency_count` ranks which skills earn a slot. It is **not** a repetition target —
  modern ATS penalize stuffing, and a human reads the document afterward.

## My Role

Sole designer and builder: schema design, migrations, analytical views, the generation
pipeline, and the verification architecture. Python and Node here are glue around a
PostgreSQL backbone — read-and-adapt level, accurate to what the work required.
