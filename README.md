# diaphanous-lex

> Follow public money and public influence from the law to the contract, with every flag backed by evidence a human can check.

`diaphanous_lex` is a library and app that detects **atypical patterns** in French public procurement and, as a stretch goal, links them to **lobbying and declared interests**. It is built on open data only.

**Status:** local prototype. Phases 0 to 2, procurement alerts, influence evidence, and HTML reports exist. BOAMP matching and P8 support explicit eForms contract references, with a configurable grace period.

See the [documentation index](docs/index.md) for current commands, rule conditions, and limits. The vision and proposed architecture below include work that does not exist yet.

---

## Vision

Two tracks share one entity graph, joined on **SIREN**:

1. **Procurement watchdog (core).** Ingest public contract data, flag suspicious patterns (a supplier winning repeatedly, contracts just under a legal threshold, amendments inflating a contract), and alert on new flags.
2. **Influence and conflicts of interest (stretch).** Cross-reference the lobbying register and declarations of interests with parliamentary amendments and votes, to show who pushed what and who is linked to which suppliers.

The procurement track has clean join keys (buyer SIRET, supplier SIRET) and is the solid core. The influence track is inferential: it shows **co-occurrence in time and theme**, never proof of causation.

> If time runs short, ship the procurement track and present the influence track as the roadmap.

---

## Principles

- **Indicators, not accusations.** Use "atypical pattern" and "risk indicator". Never state or imply corruption. Every flag shows the rule that produced it.
- **Evidence on every flag.** Each flag carries a rule id, a score, the underlying rows and links to the source datasets.
- **Names are risky.** Matching people across sources by name produces false positives. Require a second signal (SIREN, role, date) and expose a confidence level.
- **Personal data.** Executives are natural persons. Stay on their public roles and do not profile private individuals.
- **Test your own hypotheses.** Validate rules on the data (for example, check that amounts really bunch below thresholds) before presenting them as findings.

---

## Data sources

This table includes source candidates. Current company and parliamentary API access uses Hémicycle. See the [command reference](docs/reference/commands.md) for implemented API access.

| Source | Used for | Notes |
|---|---|---|
| **DECP consolidated** (data.gouv.fr) | Contracts: buyer, supplier, amount, CPV, dates, amendments | Parquet and CSV, Licence Ouverte 2.0, updated roughly daily, contracts since 2022. One market can span several rows (multiple suppliers, amendments): group by `uid`. Amendments use `modification_id`; `donneesActuelles` marks the latest version. Amounts are as stated at award time. Check the schema file for the procedure field. |
| **BOAMP** (DILA, Opendatasoft API) | Tender and award notices, early signals | Updated twice a day. Inspect the dataset schema to confirm whether award amounts and winners are structured fields. |
| **Recherche d'Entreprises API** | Company identity, activity code, executives, address | Limited to 7 calls per second: enrich only suspect suppliers and cache results. Not a full SIRENE export; use the SIRENE stock files for bulk work. Licence field is blank on the dataset page: confirm reuse terms. |
| **HATVP lobbying register (RRI)** | Lobbying organisations, actions, targeted decisions, expenses | Updated nightly. 15 base tables as CSV or JSON. Confirm join keys in each folder's documentation file. |
| **HATVP declarations of interests** | Declared roles and interests of covered officials | XML open data. Confirm which fields, which officials are covered, and the reuse conditions before relying on it. |
| **Assemblée nationale open data** | Amendments, votes, deputies | To be inspected during phase 4. |

### Procurement thresholds (keep in a dated config table)

Under decree 2025-1386, publicity and competition can be dispensed with up to:

| Contract type | Threshold (€ HT) | In force from |
|---|---|---|
| Supplies and services | 60,000 (was 40,000) | 1 April 2026 |
| Works | 100,000 | 1 January 2026 |

Notes:

- Thresholds depend on the notification date, so store them with validity dates and look them up per contract.
- Sources disagree on what applied to works before 2026. Verify before using pre-2026 works data.
- Artificially splitting a purchase to stay under the threshold is prohibited; for multi-year contracts the threshold applies to the total over the maximum duration, including renewals.

---

## Proposed architecture

The current implementation uses flat phase modules and local DuckDB tables. See the [data flow explanation](docs/explanation/data-and-evidence.md) for the implemented structure.

The proposed structure uses DuckDB over Parquet and SIREN as the company join key.

```
diaphanous_lex/
├── sources/     # one loader per dataset: decp, boamp, sirene, hatvp, assemblee
├── entities/    # companies, buyers, people; entity resolution and matching
├── rules/       # one function per detection rule -> Flag(rule_id, score, evidence, sources)
├── score/       # aggregation and ranking of flags
├── alerts/      # nightly diff, watchlists, email / RSS / webhook delivery
├── cli/         # command-line entry point
└── api/         # thin web API + evidence-card UI
```

Suggested stack: Python, DuckDB, Pydantic for models, FastAPI for the API, and a simple front end (Streamlit or a small web app).

---

## Detection rule ideas

The procurement rules now include P9, dated headcount evidence, and reviewed executive identity links. See the [procurement reference](docs/reference/procurement.md) and [influence reference](docs/reference/phase4.md) for exact implemented conditions.

### Procurement

| Id | Rule | Idea |
|---|---|---|
| P1 | Supplier concentration | Share of a buyer's spend or contracts going to one supplier; repeat wins over a time window. |
| P2 | Threshold bunching | Amounts at about 90-100% of the applicable threshold, using the dated threshold table. |
| P3 | Contract splitting | Same buyer, supplier and CPV within a short window, summing past the threshold. |
| P4 | Amendment inflation | Later modifications (`modification_id` > 0) that raise the amount substantially. |
| P5 | New or tiny supplier | Company created shortly before the notification date, or headcount that is small relative to the contract size. |
| P6 | Activity mismatch | Supplier activity code (NAF) inconsistent with the contract CPV. |
| P7 | Shared executives or addresses | Several suppliers to the same buyer sharing executives or an address (possible bid rotation). |
| P8 | Transparency gap | Awards visible in BOAMP but missing from DECP. |
| P9 | Low competition | An original procedure without publicity or competition, or a consistent original offer count of zero or one. |

### Influence and conflicts (stretch)

| Id | Rule | Idea |
|---|---|---|
| I1 | Lobbying-amendment overlap | A lobbying organisation declares action on a theme or decision, and amendments on that text appear around the same time. Shown as a timeline. |
| I2 | Declared-interest link | A deputy's declared interests or activities relate to the sector concerned by their amendments or votes. |
| I3 | Supplier-lobbyist link | A winning supplier (or its executive or group) is also a registered lobbying organisation or client. |

Coverage warning: declarations of interests only cover certain officials, so absence of a flag is not evidence of absence.

---

## Roadmap

- [x] **Phase 0: setup.** Repo, DuckDB schema, load the DECP Parquet file.
- [x] **Phase 1: procurement core.** Normalize to one row per market, add the dated threshold table, implement P1, P2, P3. This is already demo-able.
- [x] **Phase 2: enrichment.** Add SIRENE data for suspect suppliers (cached), implement P4 to P7.
- [x] **Phase 3: alerts.** Procurement changes and RSS watches work. Optional BOAMP matching uses exact buyer and contract references for P8. Install cron separately.
- [x] **Phase 4: influence track (stretch).** Load HATVP organisations and Assembly amendments and votes. I1 and I2 need reviewed local evidence. I3 uses exact SIREN links.
- [x] **Phase 5: narrative.** Local HTML case report with a supplier graph, evidence cards, and a worked example.

**Cut line:** stop after phase 3 if time is short.

---

## Demo script (about 90 seconds)

1. An alert fired overnight: open its evidence card (rule, contracts, sources).
2. Show the supplier graph: the buyer and its repeat winners.
3. Show the amounts histogram: bunching just under 60,000 €.
4. If phase 4 is done: show the supplier's executive or organisation appearing in lobbying on the relevant bill.

---

## Validation ideas

- **Threshold natural experiment.** Check that amounts bunch just below 40,000 € before 1 April 2026 and just below 60,000 € after. If the spike moved with the threshold, that supports rule P2. Only a few months of post-change data exist and DECP publication lags, so treat the result as a hypothesis, not a finding.
- **Flag-rate sanity check.** Review the top 1% of flags manually for obvious false positives and tune thresholds.
- **Data gaps.** DECP gives no completeness rate. Small contracts below the thresholds may be missing, which can hide the very pattern you are looking for.

---

## Disclaimer

`diaphanous_lex` highlights statistical patterns in open data. A flag is a reason to look closer, not a finding of wrongdoing. Always verify against the primary sources before drawing conclusions or publishing.

## License

To be decided. Note that the underlying datasets have their own terms (mostly Licence Ouverte 2.0); confirm reuse conditions for each source.

## Documentation

- [First indicators tutorial](docs/tutorials/first-indicators.md): create test contracts and a report without API access.
- [Development and data load](docs/how-to/development.md): configure secrets, load DECP, and build P1 to P7.
- [Nightly alerts](docs/how-to/nightly-alerts.md): save watches, install cron, and recover RSS output.
- [Command reference](docs/reference/commands.md): options, defaults, and selector formats for all phases.
- [Procurement reference](docs/reference/procurement.md): tables, thresholds, rule conditions, and cache limits.
- [Phase 4 evidence](docs/reference/phase4.md): influence sources and reviewed local records.
- [Case report guide](docs/how-to/phase5-case.md): export and review a buyer case.
- [Data and evidence](docs/explanation/data-and-evidence.md): data flow and interpretation limits.

## Development

This project uses `uv`. After cloning the source code, on the project directory run:

```bash
uv sync
```

Activate the virtual environment:

```bash
source .venv/bin/activate
```

Run full suite of CI tests:

```bash
make ci
```

For Phase 0, download the current `decp.parquet` from the [DECP dataset page](https://www.data.gouv.fr/datasets/donnees-essentielles-de-la-commande-publique-consolidees-format-tabulaire) and load it into DuckDB:

```bash
uv run python -m diaphanous_lex.decp --database decp.duckdb
```

The command replaces the local `decp.parquet` file and the `decp_raw` table. The old file stays unchanged if the download fails. DuckDB uses the file schema for the table. The old table does not change if the file has no `uid` column. To use a local file without a download, give its path:

```bash
uv run python -m diaphanous_lex.decp /path/to/decp.parquet --database decp.duckdb
```

Run Phase 1 after the DECP load:

```bash
uv run python -m diaphanous_lex.phase1 --database decp.duckdb
```

The command creates `decp_markets`, `procurement_thresholds`, and `procurement_flags`. Each market has one row per `uid`. The amount comes from the original award, not an amendment. Markets without an original award stay in the table, but receive no flag. Each flag has a rule ID, score, market IDs, evidence, and a source link.

P1 counts single-supplier markets by buyer and calendar year. It flags suppliers with three or more wins, five or more buyer markets, and a share of 50% or more. P2 marks original amounts from 90% to less than 100% of the valid threshold. P3 marks same-buyer, same-supplier, same-CPV awards within 30 days that sum to at least the threshold. The table omits works before 2026 because the old threshold needs confirmation. These rules give indicators, not findings.

Run Phase 2 after Phase 1:

```bash
uv run python -m diaphanous_lex.phase2 --database decp.duckdb
```

The command downloads the NAF–CPV table and reads at most 25 suppliers through the Hémicycle company API. It retains company dates and address hashes in `supplier_cache`. Entries become eligible for refresh after 30 days, but rules can still use older entries. The API limit is seven calls per second. Set `--max-suppliers 0` to make no company API calls. Use `--probabilities /path/to/probabilites-naf-cpv.csv` to use a local table.

Use `--company-evidence PATH` in Phase 2 or Phase 3 for reviewed company facts. See the [company evidence reference](docs/reference/company-evidence.md) for fields and calibration options.

P4 marks an increase of 50% or more from the original amount to the last amendment. P5 marks companies created less than one year before an award. P6 marks rare NAF and CPV pairs in the DECP table. P7 marks suppliers with different SIRENs at the same registered address for one buyer. A common office can cause this flag.

P9 marks a consistent original procedure without competition or an original offer count of zero or one. Legal exceptions can explain the result.

The creation and address conditions cover cached suppliers. Headcount and executive conditions need separate reviewed evidence. P6 uses the same DECP source as the awards, not an independent check. The API cache does not store raw addresses, executive names, or headcount. Optional reviewed company evidence supports dated headcount bounds and public executive references. Check each flag against its source before you publish it.

Install a nightly cron job at 03:00 local time:

```bash
sh scripts/install-nightly.sh
```

The script keeps other cron jobs and does not add a duplicate. The computer must be on at 03:00. Check `nightly.log` for errors. To add a watchlist, run Phase 3 once with `--watch buyer:12345678901234`. The job uses saved watchlists on later nights.

The command refreshes DECP data, runs P1 to P7 and P9, and writes one RSS file per watchlist. You can use `buyer:SIRET`, `siren:SIREN`, `department:code`, or `cpv:code`. Give more than one `--watch` option to add watches. The first run saves a baseline and creates no alerts. Later runs report only new or changed indicators.

The database keeps past alerts, and repeated runs do not create duplicates. If RSS output fails, the next run can write the files from the database. Use `--decp /path/to/decp.parquet` and `--probabilities /path/to/table.csv` to use local files. Use `--max-suppliers 0` to skip company API requests. RSS files contain source links and market IDs. They give risk indicators, not findings.

Enable P8 with `--boamp-limit 200 --decp-as-of YYYY-MM-DD` or supply local records with `--boamp PATH`. Use the actual DECP snapshot coverage date. Matching uses exact buyer SIRETs and contract references, not names or procedure UUIDs. The default grace period is 60 days. Read the [BOAMP reference](docs/reference/boamp.md) for supported formats, coverage, and alert limits.

Run Phase 4 after Phase 1:

```bash
uv run python -m diaphanous_lex.phase4 --database decp.duckdb
```

The command loads a bounded Hémicycle sample and creates `influence_flags`. It uses the API key from `AppSecrets`. I3 links suppliers to registered organisations by SIREN, including markets with several suppliers. I1 and I2 need reviewed local action and declaration files because the API lacks these datasets. Without new or stored reviewed evidence, only I3 can produce flags.

Use `--offline` to update reviewed evidence without more API requests. See the [Phase 4 evidence reference](docs/reference/phase4.md) for file fields, limits, and confidence levels.

Export the Phase 5 case report after the data load:

```bash
uv run python -m diaphanous_lex.phase5 --buyer 20009461300011 --output reports/case.html
```

Open `reports/case.html` in a browser. The report includes the amounts histogram and relevant reviewed I1/I2 timelines. It can also export a P8-only buyer.

 The report includes a supplier graph, source rows, rule evidence, and available I3 links. It needs no server or API request. Read the [case report guide](docs/how-to/phase5-case.md) for the worked example and display limits. Verify every source before publication.

Hémicycle provides company data in Phase 2 and parliamentary data in Phase 4. Phase 0 does not use its API.