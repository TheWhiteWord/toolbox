# Deep research — report-scale synthesis

Use this only when the request needs a rigorous, cited synthesis that a
short search cannot answer — an analytical report on a complex topic,
not a product pick, a top-N list, or a routine "find out about X".

## Onboarding

Ask one question before starting, unless the runtime is already given:

> "How long do you want this research task to run?"

Map to a tier and hold the budget:

| Tier | Runtime | Searches | Sources to extract |
|---|---|---|---|
| Quick | a few minutes | 3–5 | 5–10 |
| Thorough | 10–15 min | 5–10 from different angles | 15–25 |
| Exhaustive | longer / no limit | 10+ incl. primary + contrarian | 25+ |

## Decompose

Split the topic into 2–5 independent sub-questions. For breadth, delegate
one sub-question per subagent when delegation is available — each
researcher returns claims, source URLs, source-quality notes, and
uncertainty. Otherwise run sub-questions sequentially.

Build a small query matrix per sub-question: question shape → categories
(see [searxng-search.md](searxng-search.md)) × angles (news, technical,
critical, regional, primary-source).

## Collect

- `searxng_entity` first for named things — free structured facts.
- `searxng_search` across the matrix; `searxng_suggest` when a query
  misses; `time_range` where recency matters.
- Triage before extracting: skip paywalled stubs, duplicates, and thin
  pages; check `unresponsive_engines` before trusting a quiet result.
- `firecrawl_batch_scrape` the chosen URLs; `firecrawl_map` + targeted
  scrapes for a site's coverage; crawl only for genuine bulk needs.
- Never re-fetch a URL already collected this task.

## Stop rules

Stop a thread when: new searches keep returning the same domains and
claims (saturation), or the tier's budget is spent. More searching past
saturation adds noise, not evidence.

## Synthesize — deliverable

```markdown
# Research: [Topic]

## Executive Summary
2–3 paragraphs, the answer up front.

## Key Findings
Numbered, each with its source link(s).

## Detailed Analysis
Themes and evidence, synthesized — not scrape summaries.

## Contrarian Views And Risks
Counterarguments, limitations, failure modes.

## Open Questions
What remains uncertain or unverified.

## Sources
Every URL used, one line each on what it contributed.
```

Deliver that report in the answer. When the user wants it kept, pass the same
markdown to `web_save` — a path you name, or the configured save directory by
omitting `path`.

## Quality bar

- Cite a source for every factual claim.
- Prefer primary sources over secondary reporting.
- Flag conflicting evidence instead of averaging it away.
- Synthesize: connect findings into an answer, never list raw extracts.
