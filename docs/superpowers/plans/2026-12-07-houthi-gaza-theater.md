# Houthi/Gaza theater implementation plan

> **For agentic workers:** Execute inline against the user-confirmed design, with checks before publishing.

**Goal:** Add the requested “胡塞沙特战区” website entry for the agreed Houthi/Yemen and Gaza scope.

**Architecture:** Extend the existing inline match function and navigation labels, without changing news records or feed identity. Keep the existing timeline renderer and source-based publication gates.

**Tech Stack:** Static HTML/JavaScript, Python unittest, Node.js for execution of the real inline filter, existing Pages deployment.

- [ ] Add tests/test_theater_filter.py, executing index.html's actual match function with Node: legacy untagged Gaza/Houthi articles, explicit tags, Yemen geography, unrelated Saudi/Iran cases, no background-only matches and unchanged original theaters.
- [ ] Run `python -B -m unittest discover -s tests -p test_theater_filter.py` and observe the current filter fail for the new entry.
- [ ] Extend index.html regions and match; retain existing theater filters and chronological rendering. Use three equal-width columns for the user-requested single-row theater navigation.
- [ ] Document the stable new tag and backwards-compatible selection scope in docs/auto-editor.md. Do not change either automation.
- [ ] Run full unittest and pipeline/stage_pages.py. Serve the staged site, click the new button, test toggle, period/category behavior and mobile width.
- [ ] Commit and publish the tested change through the connected GitHub account with a main-head lease. Check Pages deployment and verify_live.py against the new revision.
