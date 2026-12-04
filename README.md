# cmdbscore

[![PyPI](https://img.shields.io/pypi/v/cmdbscore)](https://pypi.org/project/cmdbscore/)

Score the health of a CMDB export and get a list of the records to fix.

cmdbscore reads CSV or JSON exports of configuration items (for example the `cmdb_ci_server` and `cmdb_ci_computer` tables of a ServiceNow-style CMDB) plus an optional relationships export, and scores six things: **completeness**, **duplicates**, **staleness**, **orphans**, **correctness** and, optionally, **CSDM alignment**. You get an overall score, a score per dimension and per class, a terminal table, JSON, Markdown, a self-contained HTML report, and a CSV with one row per failing CI and reason so the clean-up can be worked through in a spreadsheet. It exits non-zero below a threshold so a pipeline can stop when data quality slips.

It runs on the Python standard library plus PyYAML, never connects to any instance (you give it exports), and works with other CMDBs through a YAML column mapping.

[Try the in-browser demo](https://shaikbasha1437.github.io/cmdbscore/) (everything runs in your browser; files are never uploaded) · [Sample export](examples)

> cmdbscore is an independent open-source project. It is not affiliated with, endorsed by or sponsored by ServiceNow, Inc.; ServiceNow is a trademark of its owner and is named here only to describe the table and column names the tool understands by default.

## Install

Python 3.9 or newer is required.

```sh
pip install cmdbscore
```

To install from the repository instead:

```sh
pip install git+https://github.com/shaikbasha1437/cmdbscore.git
```

From a checkout:

```sh
pip install -e ".[test]"
```

## Quick start

The repository ships a synthetic export: 104 CIs in six classes and 89 relationships. Every name, person and address in it is invented; addresses come from the reserved documentation ranges `192.0.2.0/24` and `198.51.100.0/24`, MAC addresses from `00:00:5E:00:53:xx`, and the only domain is `corp.example.com`.

```sh
cmdbscore score examples --as-of 2026-12-01
```

```
CMDB health 90.3 / 100 (grade A), as of 2026-12-01
104 CIs in 6 classes, 89 relationships; 71 CIs have issues (111 issues in all)

DIMENSION     WEIGHT  SCORE  ITEMS  FAILING
Completeness      25   97.9    104       14
Duplicates        20   95.2    104        5
Staleness         20   73.5    102       27
Orphans           15   85.5    193       28
Correctness       20   96.1    104       28

CLASS                      CIS  OVERALL  COMPLETENESS  DUPLICATES  STALENESS  ORPHANS  CORRECTNESS
cmdb_ci_server              51     84.4          97.6        90.2       58.0     77.8         93.3
cmdb_ci_computer            36     93.8          99.1       100.0       85.7     80.6         98.8
cmdb_ci_business_app         4     94.5          91.7       100.0      100.0     85.7         93.8
cmdb_ci_service_auto         5     94.7          96.7       100.0       80.0     96.8        100.0
cmdb_ci_service_business     4     96.9          95.0       100.0      100.0     87.5        100.0
cmdb_ci_service_technical    4     98.1         100.0       100.0      100.0     87.5        100.0

Lowest-scoring items (showing 6 of 74):
SCORE  NAME                      CLASS                 FIRST ISSUE
 45.0  srv-web-03                cmdb_ci_server        Same name and domain as 'srv-web-03' (+2 more)
 59.2  srv-batch-02              cmdb_ci_server        Required field 'os' is empty (+3 more)
 60.0  srv-app-06                cmdb_ci_server        Shares serial number 'SN20866743' with 'lt-ex-0006' (+1 more)
 60.0  srv-batch-06              cmdb_ci_server        Shares MAC address '00:00:5e:00:53:09' with 'srv-app-01' (+1 more)
 60.8  Archive Retrieval - Prod  cmdb_ci_service_auto  Recommended field 'support_group' is empty (+2 more)
 65.0  srv-web-02                cmdb_ci_server        Not seen for 95 days (limit 60), from last_discovered (+1 more)
```

(`--as-of` fixes the date staleness is measured from, so the numbers above are reproducible. Without it, today's date is used. Add `--csdm` to include the CSDM checks: the overall score on the sample is then 89.0.)

Write every report at once and fail the build when the score is low:

```sh
cmdbscore score exports/ \
  --json health.json --markdown health.md --html health.html --failing-csv fix-list.csv \
  --fail-under 80 --min-dimension duplicates=90
```

Generate the sample again, or print the default configuration to start your own:

```sh
cmdbscore sample ./try-me
cmdbscore init-config -o cmdbscore.yml
```

## Input

Pass files or folders (folders are searched, not recursively, for `*.csv` and `*.json`). Several exports can be mixed in one run.

- **CSV** with a header row. Header names are matched without regard to case, spaces or punctuation, so `Serial Number`, `serial_number` and `Serial-Number` are the same column. A leading byte-order mark and blank rows are ignored.
- **JSON** as a list of objects, or an object holding the list under `result` (the ServiceNow Table API shape), `records`, `items`, `data` or `rows`. A value written as `{"value": ..., "display_value": ...}` (a reference) is read as its `value`, or its `display_value` when the value is empty.
- **Class** of a CI: the `sys_class_name` column when it has a value, otherwise the file name without its extension (`cmdb_ci_server.csv` gives `cmdb_ci_server`).
- **Relationships**: files named `cmdb_rel_*`, or with `parent` and `child` columns and no `name` column, or any file given with `-r/--relationships`. Each row is a `parent`, a `child` and an optional `type` (such as `Depends on::Used by`). An endpoint matches a CI by its `sys_id`, or by name when no id matches.
- **Identity**: a CI is identified by its `sys_id`, else its name. A repeated `sys_id` keeps the first record and adds a note to the report.

### Other CMDBs: column mapping

Fields are named as in the ServiceNow CMDB (`name`, `serial_number`, `ip_address`, `mac_address`, `dns_domain`, `install_status`, `last_discovered`, `sys_updated_on`, `owned_by`, `support_group`, `assigned_to`, `sys_id`, `sys_class_name`). Map them to your columns in a YAML (or JSON) file:

```yaml
# cmdbscore.yml
columns:
  sys_id: asset_key
  name: hostname
  sys_class_name: ci_type
  serial_number: serial
  install_status: lifecycle
  last_discovered: last_seen
  owned_by: owner
relationship_columns:
  parent: source
  child: target
  type: relation
```

```sh
cmdbscore score exports/ -c cmdbscore.yml
```

Any key you leave out keeps its default. Mappings merge key by key; lists (for example a list of required fields) replace the default list.

## How scores are calculated

Every dimension gives each thing it checks (an *item*, usually a CI) a value from 0 to 1. A dimension's score is the mean of its items times 100. A class's score for a dimension is the mean over the items that belong to that class, and a class's overall score is the weighted mean of its dimension scores. The overall score is the weighted mean of the dimension scores. A dimension that does not apply (see below) is left out, and a weight of 0 removes a dimension from the overall score while still reporting it. Scores are rounded half up to one decimal. Grades: A at 90 or more, B at 80, C at 70, D at 60, otherwise F.

Default weights: completeness 25, duplicates 20, staleness 20, orphans 15, correctness 20, CSDM 10 (CSDM only counts when enabled). Change them under `weights`.

### Completeness

For each CI, take the required and recommended fields configured for its class (`completeness.classes`, falling back to `default`). A required field is worth 2 points and a recommended field 1 (`completeness.weights`). The CI's value is the points for fields that have a value divided by all the points; a CI with nothing to check scores 1. An empty or whitespace-only value counts as missing. If an export has no column at all for a field, the field counts as empty and a note says so once per class.

Defaults: every class needs `name` and `install_status`; servers also need `ip_address`, `serial_number` and `os`; computers need `serial_number`, `manufacturer` and `model_id`. See `cmdbscore init-config` for the full list.

### Duplicates

CIs are matched by the rules in `duplicates.rules`:

| Rule | Two CIs match when |
| --- | --- |
| `serial_number` | they have the same serial number (case-insensitive). Placeholders such as `unknown`, `n/a`, `TBD`, or one repeated character (`0000`) never match. Matching works across classes. |
| `mac_address` | they have the same valid MAC address, whatever the separator style. Matching works across classes. |
| `name_domain` | they are in the same class and have the same name and `dns_domain`, ignoring case. |
| `fuzzy_name` | they are in the same class and their names are very similar: lower-case, keep the part before the first dot, keep only letters and digits, then similarity = 1 minus the Levenshtein distance divided by the longer length is at least `fuzzy_threshold` (0.9). Names shorter than `fuzzy_min_length` (6) are skipped, and so are pairs whose names differ only in their numbers (`web-server-01` and `web-server-02` are different machines). |

Matches are joined into groups: if A matches B and B matches C, all three are one group. In each group the first CI in the input is kept as the original and the others are *redundant*. A redundant CI has value 0, every other CI has value 1. So the dimension score is the share of CIs that are not redundant. Every member of a group gets a reason in the fix list so the group can be reviewed together. Fuzzy matching compares every pair inside a class, so it is skipped (with a note) for classes larger than `fuzzy_max_cis_per_class` (3000).

### Staleness

The CI's last-seen time is the first field of `staleness.fields` (default `last_discovered`, then `sys_updated_on`) that holds a valid date. Dates may be `YYYY-MM-DD`, or `YYYY-MM-DD hh:mm[:ss]` with a space or `T`, optionally ending in `Z`. A CI is stale when `age > limit`, where age is the whole days between that time and the end of the `--as-of` day, and the limit is `staleness.days` for its class or `default` (60 days; computers 90). A fresh CI scores 1, a stale one or one with no usable date scores 0. CIs whose `install_status` is in `staleness.skip_install_status` (default `retired`) are not scored.

### Orphans

Needs a relationships export; without one the dimension is skipped. The items are the CIs and the relationship rows.

- A CI scores 1 when it appears in at least one valid relationship and 0 when it has none. Classes in `orphans.exempt_classes` are not scored.
- A relationship scores 0 when an endpoint is empty or not in the export (a *dangling* relationship), or when it links a CI to itself; otherwise 1. A dangling or self relationship does not count as a connection for the CI.

A relationship is attributed to the class of the CI it does resolve to, for the per-class scores.

### Correctness

Each CI has a set of checks; the value is the share that pass. Only the checks that apply are counted:

| Check | Applies when | Fails when |
| --- | --- | --- |
| Name | the name is set | the name is a placeholder from `correctness.placeholder_names` (`test`, `tbd`, `unknown`, ...) |
| IP address | `ip_address` is set | it is not a valid IPv4 or IPv6 address, or is not a usable host address (`0.0.0.0`, loopback, link-local, multicast, broadcast) |
| MAC address | `mac_address` is set | it is malformed, all zeros or all ones, or a multicast address |
| Serial number | `serial_number` is set | it is a placeholder (`correctness.placeholder_serials`, or one repeated character) |
| Install status | `install_status` is set | it is not in `correctness.allowed_install_status` (case-insensitive; labels such as `Installed` and the numeric choices 1 to 8) |
| Dates | each of the `staleness.fields` is set | the date cannot be parsed, or is after the end of the `--as-of` day |
| Ownership | always | fewer than `correctness.ownership.min_filled` (default 1) of `owned_by`, `support_group`, `assigned_to` have a value |

A CI with no values for the optional checks is judged on its ownership, plus its name when it has one.

### CSDM alignment (optional)

Turn on with `--csdm` or `csdm.enabled: true`; it needs a relationships export. Each CI whose class is listed under `csdm.classes` is one item, scoring 1 when it is linked (in either direction) to something that fits its role and 0 otherwise:

| Role | Default class | Must be linked to at least one |
| --- | --- | --- |
| Business service | `cmdb_ci_service_business` | technical service, application service or business application |
| Technical service | `cmdb_ci_service_technical` | application service, or a CI that is not in any of these roles |
| Application service | `cmdb_ci_service_auto` | CI that is not in any of these roles |
| Business application | `cmdb_ci_business_app` | application service |

The default class names follow common CSDM table names; change them under `csdm.classes` to match how your instance models services.

### Per-CI score

The fix list ranks CIs by a per-CI score: the weighted mean, with the same weights, of that CI's values in the dimensions that apply to it.

## Outputs

| Option | What it writes |
| --- | --- |
| `--format table\|json\|markdown\|html\|csv\|none` | What goes to standard output (default `table`). |
| `--json FILE`, `--markdown FILE`, `--html FILE` | Also write that report to a file. The HTML is one self-contained file with no scripts or network requests. |
| `--failing-csv FILE` | One row per issue: `subject_type, ci_id, name, class, ci_score, dimension, severity, code, reason, remediation`. Worst CIs first; relationship problems follow. Text starting with `=`, `+`, `-` or `@` is prefixed with `'` so a spreadsheet does not run it. |
| `--github-summary` | Append the Markdown report to `$GITHUB_STEP_SUMMARY`. |
| `--top N` | Rows of failing items in the table (default 15). |

Severity is `high` (missing required field, no owner, dangling relationship), `medium` or `low` (recommended field empty, similar name, odd timestamp). `code` is a stable identifier such as `stale` or `duplicate_serial`.

### Exit status

| Status | Meaning |
| --- | --- |
| 0 | Scored; every threshold met. |
| 1 | `--fail-under SCORE` (overall) or `--min-dimension NAME=SCORE` (repeatable) was not met. The reason goes to standard error. |
| 2 | Unreadable input, invalid configuration or bad options. |

### In GitHub Actions

```yaml
- run: pip install cmdbscore
- run: |
    cmdbscore score exports/ --as-of "$(date -u +%F)" \
      --markdown health.md --failing-csv fix-list.csv \
      --fail-under 80 --github-summary
- uses: actions/upload-artifact@v4
  if: always()
  with:
    name: cmdb-health
    path: |
      health.md
      fix-list.csv
```

## Configuration reference

`cmdbscore init-config` prints every default. The top-level keys are:

| Key | What it controls |
| --- | --- |
| `columns`, `relationship_columns` | Map field names to your column names. |
| `weights` | Weight per dimension (0 or more). |
| `completeness` | `weights` (required/recommended points) and `classes`, a map of class name to `required` and `recommended` field lists, with a `default` entry. |
| `duplicates` | `rules`, `fuzzy_threshold`, `fuzzy_min_length`, `fuzzy_max_cis_per_class`. |
| `staleness` | `fields`, `days` (a map with a `default` entry and per-class overrides), `skip_install_status`. |
| `orphans` | `exempt_classes`. |
| `correctness` | `allowed_install_status`, `ownership` (`fields`, `min_filled`), `placeholder_names`, `placeholder_serials`. |
| `csdm` | `enabled` and `classes` (role to list of class names). |

Class names are matched without regard to case. Unknown top-level keys are rejected so typos do not pass silently.

## The browser demo

[The demo page](https://shaikbasha1437.github.io/cmdbscore/) loads the sample or any CSV and JSON files you drop on it, with an optional JSON version of the configuration, and shows the scores, the classes and a filterable list of failing CIs, with downloads for the fix list, JSON and Markdown. **All processing happens in the page; nothing is uploaded.** It is plain JavaScript with no libraries. `docs/cmdbscore.js` is a port of the Python scoring code, and the test suite runs both on the sample, on a second dataset with custom columns and settings, and on a table of edge cases (IPv6, MAC styles, dates, CSV quoting), and requires identical results.

## Development

```sh
python -m venv .venv && . .venv/bin/activate
pip install -e ".[test]"
ruff check src tests scripts && ruff format --check src tests scripts
pytest --cov
python scripts/build_samples.py   # regenerate examples/ and docs/data.js after changing the sample or defaults
```

The tests include a hygiene scan that fails when the repository contains secrets, personal contact details or other wording that must not be published, and a check that `examples/` and `docs/data.js` match their generators. The parity tests need Node.js 18 or newer and are skipped without it.

## License

MIT. See [LICENSE](LICENSE). Changes are listed in [CHANGELOG.md](CHANGELOG.md).
