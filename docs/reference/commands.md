# Command reference

Run commands from the repository root with `uv run python -m diaphanous_lex.MODULE`. Replace `MODULE` with a module name from this page. Each command accepts `--help` without source requests.

All modules accept `--database PATH`, with default `decp.duckdb`. Relative paths use the current directory. There is no combined application command or web server.

## Phase 0: `decp`

| Argument | Default | Meaning |
|---|---|---|
| `parquet` | Download current DECP | Optional positional path to a local Parquet file |

The default download replaces `decp.parquet` in the current directory. The command replaces `decp_raw`. See the [data load guide](../how-to/development.md).

## Phase 1: `phase1`

This command has no options other than `--database` and `--help`. It needs `decp_raw`. It replaces `decp_markets`, `procurement_thresholds`, and `procurement_flags`.

## Phase 2: `phase2`

This command needs the Phase 1 tables.

| Option | Default | Meaning |
|---|---|---|
| `--probabilities PATH` | Download current CSV | Local NAF–CPV table |
| `--max-suppliers N` | 25 | Maximum company requests per run, zero or greater |
| `--company-evidence PATH` | Preserve stored records | Reviewed dated company facts |
| `--max-headcount N` | 9 | P5 headcount upper bound |
| `--min-contract-eur N` | 1000000 | P5 minimum positive award amount |

The default CSV target is `probabilites-naf-cpv.csv`. The command updates `supplier_cache` and replaces `naf_cpv_probabilities` and `phase2_flags`. Zero company requests do not prevent a CSV download.

## Phase 3: `phase3`

This command runs Phase 0, Phase 1, and Phase 2 before alert storage and RSS export. It does not need tables from an earlier manual run.

| Option | Default | Meaning |
|---|---|---|
| `--decp PATH` | Download current Parquet | Local DECP file |
| `--probabilities PATH` | Download current CSV | Local NAF–CPV table |
| `--max-suppliers N` | 25 | Maximum company requests per run, zero or greater |
| `--feeds PATH` | `feeds` | RSS output directory |
| `--watch SELECTOR` | No new selectors | Add a persistent watch, repeat for more watches |
| `--boamp PATH` | None | Local JSON array of BOAMP records |
| `--boamp-limit N` | 0 | API notice cap from 1 to 10000, or zero to disable fetch |
| `--decp-as-of DATE` | None | DECP snapshot coverage date, necessary when BOAMP is active |
| `--grace-days N` | 60 | Non-negative BOAMP publication delay |
| `--company-evidence PATH` | Preserve stored records | Reviewed dated company facts |
| `--max-headcount N` | 9 | P5 headcount upper bound |
| `--min-contract-eur N` | 1000000 | P5 minimum positive award amount |

### Watch selectors

| Selector | Accepted value | Match |
|---|---|---|
| `buyer:SIRET` | 14 ASCII digits | Indicator buyer |
| `siren:SIREN` | 9 ASCII digits | First nine digits of a normalized single supplier in the indicator markets |
| `department:CODE` | 2 or 3 ASCII digits, `2A`, or `2B` | Buyer department from consistent original source rows |
| `cpv:CODE` | 8 ASCII digits | Exact normalized CPV code, not a prefix |

Selectors check format, not identifier checksums or department existence. A department watch uses the buyer location, not the contract delivery location. A SIREN watch does not cover shared-supplier markets without a normalized single supplier.

See the [nightly guide](../how-to/nightly-alerts.md) for baseline behavior, the schedule, and feed recovery.

## BOAMP comparison: `boamp`

This command needs `decp_raw`, including its `id` and `acheteur_id` columns.

| Option | Default | Meaning |
|---|---|---|
| `--boamp PATH` | None | Local JSON array, omit for API fetch |
| `--boamp-limit N` | 200 | Fetch cap from 1 to 10000 notices |
| `--decp-as-of DATE` | Required | DECP snapshot coverage date |
| `--grace-days N` | 60 | Non-negative publication delay |

The command replaces BOAMP comparison tables, not DECP tables. It does not export feeds. See the [BOAMP reference](boamp.md) for formats, matching, and coverage limits.

## Phase 4: `phase4`

This command needs Phase 1 data and API access for source refresh. Offline mode needs existing Phase 4 source tables.

| Option | Default | Accepted value |
|---|---|---|
| `--organizations N` | 10000 | 1 to 20000 register rows |
| `--amendments N` | 200 | 1 to 10000 amendment rows |
| `--ballots N` | 2 | 0 to 20 ballots |
| `--actions PATH` | Preserve stored records | Local JSON array of reviewed actions |
| `--interests PATH` | Preserve stored records | Local JSON array of reviewed interests |
| `--offline` | False | Rebuild evidence and indicators without API requests |

Each selected ballot contributes up to 2000 individual votes. The [Phase 4 reference](phase4.md) defines evidence fields, table names, and confidence limits.

## Phase 5: `phase5`

This command needs Phase 1 data. Phase 2 and Phase 4 tables are optional.

| Option | Default | Accepted value |
|---|---|---|
| `--buyer SIRET` | Required | 14 ASCII digits |
| `--output PATH` | `reports/case.html` | HTML destination |
| `--max-suppliers N` | 12 | Positive graph supplier limit |
| `--max-cards N` | 20 | Positive evidence card limit |
| `--max-rows N` | 100 | Positive source row limit per card |

Here, `--max-suppliers` controls display size, not API requests. The command reads the database without changes and replaces the output file after successful export. It creates parent directories when necessary.

The report includes P1 to P9 and relevant I1 to I3 records. It includes a dated threshold histogram and a reviewed influence timeline. See the [case report guide](../how-to/phase5-case.md).

## API configuration

`AppSecrets` reads `HEMICYCLE_API_KEY` from the environment or `./conf/secrets.env`. The environment takes priority. Phase 2 requests company data from `https://api.hemicycle.ai/v1/entreprises`.

Phase 4 requests datasets from `https://api.hemicycle.ai/v1/jeux/interroger`. Both modules use API version `2026-10-01`. Phase 0 and Phase 1 do not use Hémicycle.

See the [development guide](../how-to/development.md) for secret storage and development checks.
