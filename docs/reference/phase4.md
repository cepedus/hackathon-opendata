# Phase 4 evidence reference

## Command

```bash
uv run python -m diaphanous_lex.phase4 --database decp.duckdb
```

A source refresh needs the Phase 1 tables and `HEMICYCLE_API_KEY`. Offline updates use existing source tables without a key. `AppSecrets` reads the key from the environment or `conf/secrets.env`. Hémicycle supplies the HATVP register, Assembly amendments, public ballots, and individual votes. The API version is `2026-10-01`.

| Option | Default | Meaning |
|---|---|---|
| `--organizations` | 10000 | Maximum register rows |
| `--amendments` | 200 | Maximum amendment rows, ordered by deposit date |
| `--ballots` | 2 | Maximum ballots, ordered by vote date |
| `--actions` | Preserve stored records | Local JSON array of reviewed HATVP actions |
| `--interests` | Preserve stored records | Local JSON array of reviewed company interests |
| `--offline` | False | Reuse source tables without API requests |

The API returns the latest dates first. Each ballot includes up to 2000 individual votes. Limits control cost and scope, not a complete history. `influence_coverage` records the limits and row counts. HATVP actions and declarations are not available in the inspected Hémicycle catalog. Without local evidence, I1 and I2 produce no flags.

A source refresh preserves stored actions and interests when their options are absent.

## Offline evidence update

After one source load, import reviewed files without more API requests:

```bash
uv run python -m diaphanous_lex.phase4 --database decp.duckdb --offline --actions /path/to/actions.json --interests /path/to/interests.json
```

An omitted file preserves the corresponding stored records. An explicit empty array clears them. The command updates evidence counts and indicators in one transaction without a change to source fetch dates.

Tests use marked fixtures. They do not provide verified live actions or declarations. Review real HATVP and Assembly sources before you supply production files.

## Local action records

Each action needs these fields:

| Field | Meaning |
|---|---|
| `organization_id` | Exact `id` from `influence_organizations` |
| `text_ref` | Exact Assembly text reference from `influence_amendments` |
| `valid_from` | First action date, in `YYYY-MM-DD` format |
| `valid_until` | Last action date, inclusive |
| `source_url` | HTTPS HATVP source for the action and text link |

Only use a text reference after manual review of the action source. The loader checks the URL host and dates, but does not verify source content. A shared topic alone does not establish the text reference.

## Local interest records

Each interest needs these fields:

| Field | Meaning |
|---|---|
| `actor_ref` | Exact Assembly actor ID, such as `PA123` |
| `siren` | Nine-digit company SIREN |
| `valid_from` | First date of the declared role |
| `valid_until` | Last date of the declared role, inclusive |
| `source_url` | HTTPS HATVP declaration source |
| `actor_source_url` | HTTPS Assembly source that verifies the actor link |

The reviewer must verify both the declaration and the actor link. The code does not match people by name. It does not load personal addresses or executive lists. Unknown fields and invalid dates cause an error before API requests.

## Tables and rules

The command replaces these tables in one database transaction:

- `influence_organizations`: register IDs, national IDs, and organisation names.
- `influence_amendments`: amendment IDs, text references, authors, dates, and content.
- `influence_ballots`: public ballot IDs, dates, and titles.
- `influence_votes`: exact ballot and actor references, with vote positions.
- `influence_actions` and `influence_interests`: the reviewed local evidence.
- `influence_flags`: rule ID, score, confidence, reference IDs, and evidence links.
- `influence_coverage`: fetch time, configured limits, and actual counts.

I1 matches an action and an amendment on the same text during the action period. Its confidence is low. This is a timeline link, not proof of influence.

I2 matches an amendment author to a declared company interest during its valid period. The amendment must cite the exact SIREN after the word `SIREN`, with optional spaces or a colon. Its confidence is medium. It does not infer a sector link or a link from vote titles.

I3 joins supplier SIRETs to register national IDs on the first nine digits. Only nine-digit register IDs qualify. It includes shared-supplier markets, but excludes amendment-only rows. Its confidence is high for company identity, not for wrongdoing. A supplier can register lawfully.

Scores are rule weights, not probabilities. Votes remain source evidence and do not imply a link to a bill or amendment without an exact reference. Phase 4 does not change procurement alerts or the nightly job. An absent flag does not prove an absent interest.
