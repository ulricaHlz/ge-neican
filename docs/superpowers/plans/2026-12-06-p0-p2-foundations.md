# ge-neican P0–P2 Foundations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Repair the renamed-repository automation and add verified foundations for country/language sources, resilient audio work queues, two-axis editorial scoring, and typed event relations.

**Architecture:** Preserve the existing static-site and pipeline layout. Add small deterministic validators and state-transition modules beside the current pipeline, then use unit tests and repository data validation to prove the contracts without claiming live network or ASR success.

**Tech Stack:** Python standard library, `unittest`, JSON registries, GitHub Pages, Codex automation.

---

### Task 1: Establish a clean branch and baseline

**Files:**
- Inspect: `tests/test_publisher.py`
- Inspect: `tests/test_editorial_graph.py`

- [ ] Create branch `codex/p0-p2-foundations` from the current `main` checkout.
- [ ] Run `python -m unittest discover -s tests -v`; expect the existing suite to pass before changes.
- [ ] Record the current remote head and keep unrelated files unchanged.

### Task 2: Add country/language source-registry contracts

**Files:**
- Create: `pipeline/source_registry.py`
- Create: `tests/test_source_registry.py`
- Modify: `registry/sources.json`

- [ ] Write failing tests that require stable source IDs, non-empty `countries` and BCP-47-style `languages`, valid source types and methods, and unique IDs.
- [ ] Run `python -m unittest tests.test_source_registry -v`; expect failures for the absent module or absent fields.
- [ ] Implement `validate_sources()` and add explicit country/language metadata to every existing source without asserting that pending feeds are healthy.
- [ ] Re-run the focused test and then the full suite; expect all tests to pass.
- [ ] Commit the source-registry contract and data migration.

### Task 3: Add a deterministic audio retry queue

**Files:**
- Create: `pipeline/audio_queue.py`
- Create: `tests/test_audio_queue.py`
- Modify: `README.md`

- [ ] Write failing tests for cross-platform episode deduplication, all episodes in the last 24 hours, retryable failed/pending episodes in the last 72 hours, attempt caps, and preservation of private transcript status.
- [ ] Run `python -m unittest tests.test_audio_queue -v`; expect failure because the queue module does not exist.
- [ ] Implement pure queue reconciliation and retry selection functions with no credentials, downloads, or unverified success claims.
- [ ] Document the queue contract and distinguish deterministic queue readiness from live download/ASR availability.
- [ ] Re-run focused and full tests; expect all tests to pass.
- [ ] Commit the audio queue foundation.

### Task 4: Add two-axis editorial scoring and A/B/C classification

**Files:**
- Create: `pipeline/editorial_scoring.py`
- Create: `tests/test_editorial_scoring.py`
- Modify: `README.md`

- [ ] Write failing tests for component bounds, weighted immediate and longitudinal scores, deterministic A/B/C/exclude boundaries, and verification remaining a separate publication gate.
- [ ] Run `python -m unittest tests.test_editorial_scoring -v`; expect failure because the scoring module does not exist.
- [ ] Implement documented component weights and classification thresholds using integer inputs from 0 through 5.
- [ ] Re-run focused and full tests; expect all tests to pass.
- [ ] Commit the scoring standard.

### Task 5: Add typed event-relation validation

**Files:**
- Modify: `pipeline/editorial_graph.py`
- Modify: `tests/test_editorial_graph.py`
- Modify: `README.md`

- [ ] Add failing tests for typed edges, unknown event references, unsupported relation types, and causal claims without claim-level evidence.
- [ ] Run `python -m unittest tests.test_editorial_graph -v`; expect the new assertions to fail.
- [ ] Extend `build()` to validate and emit relation edges while preserving the existing topic grouping behavior.
- [ ] Re-run focused and full tests; expect all tests to pass.
- [ ] Commit the relation standard.

### Task 6: Verify deployment and automation boundary

**Files:**
- Inspect: `.github/workflows/static.yml`
- Inspect: `.github/workflows/collector-pilot.yml`
- Inspect: `index.html`

- [ ] Replace only the old repository name in automation `Automation_3318c8b278988191b5bdd4f4e03ea9af`, preserving its schedule, status, model, and all other prompt rules; do not touch the separate hourly chat monitor.
- [ ] Re-read the automation and confirm the old name is absent and `ulricaHlz/ge-neican` is present.
- [ ] Run the full unit suite and JSON parsing checks.
- [ ] Check the live Pages URL and its `data/index.json` path; record HTTP evidence and deployment limits.
- [ ] Inspect the final diff for credentials and unrelated changes, then commit any final documentation adjustment.
