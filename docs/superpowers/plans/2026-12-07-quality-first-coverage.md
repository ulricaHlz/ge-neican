# Quality-first five-continent coverage implementation plan

> **For agentic workers:** Use inline execution with verification at each checkpoint. Steps use checkbox syntax for tracking.

**Goal:** Aim for ten valuable independent events per continent per day without weakening verification, publishing every four hours through the existing shared website/RSS pipeline.

**Architecture:** Keep the existing scheduler, editorial-inbox, publication receipts and Pages verifier. Store coverage semantics in editorial_preferences.json and explain them in auto-editor.md. Expand sources.json with regional media and official indexes consumed by the existing discovery workflow. No new scheduler or changes to the hourly chat monitor.

**Tech Stack:** Python unittest, JSON registries, existing GitHub Actions and hosted website automation.

## Task 1: Coverage policy and sources

- [ ] Add daily_coverage to registry/editorial_preferences.json: five regions, target 10, Asia/Singapore, quality_first, separate new/update/history/backfill counts, no duplicate cross-continent credit.
- [ ] Add geographically diverse HTTPS source indexes with country/language/type, collection method and bounded article patterns to registry/sources.json. New endpoints start pending_validation.
- [ ] Run `python -B -m unittest tests.test_source_registry` and actual source collection. Record blocked/empty/stale results honestly; never label discovery as verification or publication.
- [ ] Extend docs/auto-editor.md with source fallback, per-round geographic coverage, event merging, historical context and end-to-end acceptance requirements. Preserve two-source gates and existing audio workflow.

## Task 2: Fix New Zealand official-source recognition

- [ ] Add a regression case to tests/test_auto_editor.py: an actually-read govt.nz policy announcement plus another source passes; a deceptive govt.nz.evil.test host and an official military result claim fail.
- [ ] Run `python -B -m unittest tests.test_auto_editor`; verify failure before the fix.
- [ ] Add only `.govt.nz` to the existing official-domain suffixes in pipeline/auto_editor.py; do not change source count, independence, uncertainty or eligible announcement types.
- [ ] Re-run the regression and full `python -B -m unittest discover -s tests`.

## Task 3: Deploy and update the existing website automation

- [ ] Inspect diff; commit and publish changes to main using normal fast-forward integration, preserving concurrent news updates.
- [ ] Append the user-approved quality-first policy to the existing website task only. Preserve its complete original prompt, four-hour schedule, daily 08:00 coverage and 12:00 audio handling.
- [ ] Read back saved instructions and frequency. Do not edit, pause or run the original hourly monitoring task.
- [ ] Check discovery source receipts, Pages job, release revision, public archives and four feeds. Report actual failures rather than a promise of fifty published items.
- [ ] Distinguish this policy/source deployment from a completed scheduled editorial run.
