# Changelog

## 0.1.0

First release.

- Score a CMDB export on completeness, duplicates, staleness, orphans, correctness and optional CSDM alignment, with documented formulas, per-class and overall scores and a per-CI score.
- Read CSV and JSON exports (including the ServiceNow Table API shape) and an optional relationships export; map columns for other CMDBs with a YAML or JSON configuration.
- Terminal table, JSON, Markdown, self-contained HTML and a CSV of failing CIs with reasons and remediation hints.
- `--fail-under` and `--min-dimension` for CI use; `--github-summary` for GitHub Actions.
- `cmdbscore sample` and `cmdbscore init-config` commands, and a synthetic sample export that uses reserved documentation addresses only.
- A static demo page that scores files entirely in the browser, checked against the Python implementation by the test suite.
