# diaphanous-lex

> Follow public money and public influence from the law to the contract, with every flag backed by evidence a human can check.

`diaphanous_lex` is a library and app that detects **atypical patterns** in French public procurement and, as a stretch goal, links them to **lobbying and declared interests**. It is built on open data only.

**Status:** planning / hackathon prototype. Nothing below is implemented yet unless its checkbox is ticked.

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

## Architecture

DuckDB over Parquet, one pipeline, SIREN as the join key.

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

## Detection rules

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
| P9 | Low competition | Procedure type indicating no or limited competition (field to confirm in the schema). |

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
- [ ] **Phase 1: procurement core.** Normalize to one row per market, add the dated threshold table, implement P1, P2, P3. This is already demo-able.
- [ ] **Phase 2: enrichment.** Add SIRENE data for suspect suppliers (cached), implement P4 to P7.
- [ ] **Phase 3: alerts.** Nightly job that diffs new DECP data, applies the rules, and notifies watchlists (buyer, SIREN, department, CPV). Add BOAMP for early signals and P8.
- [ ] **Phase 4: influence track (stretch).** Link HATVP organisations to SIREN, load Assemblée amendments and votes, implement I1 to I3.
- [ ] **Phase 5: narrative.** One end-to-end case study with a supplier graph and evidence cards.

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

Hémicycle provides parliamentary data for a later phase. Phase 0 does not use its API.