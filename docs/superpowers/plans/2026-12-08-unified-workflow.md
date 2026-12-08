# Unified news workflow implementation plan

**Goal:** Keep one lead queue, one editorial publisher and one evidence-based operational report.
**Architecture:** Retain immutable source receipts; derive a bounded report using existing status code. Relay and audio only enqueue leads; the four-hour editor owns verification and publishing. Pages adds revision-bound online acceptance to the same report format.
**Tech Stack:** Python standard library, existing GitHub Actions, existing Codex automations.

- [ ] Add regression tests for publication vs approval, theater unique counts, missing/stale audio, and revision-bound deployment evidence.
- [ ] Implement pipeline/workflow_report.py; reuse editorial_status rather than another decision database.
- [ ] Integrate into lead_queue and existing Pages/queue workflows; no new schedule.
- [ ] Replace obsolete relay/editor/audio instructions with shared workflow responsibilities; preserve schedules and original hourly task.
- [ ] Run all tests and real-data report/staging; commit only intended files with a current-main lease.
- [ ] Read back automation settings and verify CI/Pages report artifact.
