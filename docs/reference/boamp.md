# BOAMP matching and P8

## Sources and scope

The [official BOAMP dataset](https://www.data.gouv.fr/datasets/boamp) publishes DILA notices and API documentation. The loader uses its public [BOAMP API](https://www.boamp.fr/api/explore/v2.1/catalog/datasets/boamp/records). It needs no API key.

The loader accepts eForms `ContractAwardNotice` records with one identified buyer and explicit awarded contract references. It skips legacy formats, missing buyer SIRETs, multiple buyers, and contracts without usable references. It does not match names, descriptions, procedure UUIDs, or internal `CON-0001` identifiers.

The inspected fields are `efac:ContractReference/cbc:ID`, `cbc:IssueDate`, and the buyer organisation references. A `selec-w` lot result must reference the settled contract. Buyer organisation IDs resolve through `efac:Organizations` to a 14-digit `cbc:CompanyID`.

## Commands

Load DECP first. Give the actual coverage date of that snapshot, not the current date of an old local file:

```bash
uv run python -m diaphanous_lex.boamp --database decp.duckdb --decp-as-of 2026-11-14 --boamp-limit 200 --grace-days 60
```

The command fetches at most 200 notices, newest first, whose publication dates precede the grace cutoff. It requests pages of at most 100 records. The configurable fetch limit accepts 1 to 10000 notices.

To compare a local snapshot without network access:

```bash
uv run python -m diaphanous_lex.boamp --database decp.duckdb --decp-as-of 2026-11-14 --boamp /path/to/awards.json
```

The file must contain a JSON array of API records or reviewed contract records. For API records, preserve `nature`, `idweb`, `dateparution`, and the JSON string `donnees`. Do not supply the API response envelope.

## Reviewed contract records

Use reviewed records for source formats that the automatic parser does not support. Verify the buyer and actual contract identifier against the notice before import. A consultation reference alone does not establish the contract identifier.

```json
[
  {
    "notice_id": "25-123",
    "buyer_id": "12345678901234",
    "contract_id": "2025-CONTRACT-01",
    "awarded": "2025-01-01",
    "published": "2025-01-02",
    "supplier_ids": ["98765432100001"],
    "cpv": "12345678",
    "department": "75"
  }
]
```

These identifiers are examples, not verified source evidence. All fields except `supplier_ids`, `cpv`, and `department` are mandatory. Optional suppliers default to an empty list. Unknown fields, invalid identifier formats, and award dates after publication cause an error.

`department` means buyer department, not delivery location. The native parser leaves supplier, CPV, and department fields empty. It does not infer these fields from notice titles or publication departments.

## Matching and P8 conditions

The match uses exact equality on BOAMP `buyer_id` and `contract_id` against DECP `acheteur_id` and `id`. It reads all raw versions, including amendments. It does not alter case, punctuation, or leading zeros.

| Status | Meaning |
|---|---|
| `matched` | At least one exact raw reference exists, with at most one distinct market UID |
| `ambiguous` | The reference identifies more than one distinct market UID |
| `outside_coverage` | An unmatched award predates 2022 |
| `pending` | The later award or publication date remains inside the grace period |
| `missing` | No exact reference exists after the grace period, within the supported date range |

Only `missing` records produce P8 indicators. The default grace period is 60 days. Set `--grace-days` to any non-negative integer. A date exactly at the cutoff qualifies.

The P8 score is 0.5, not a probability. Its evidence contains the notice, contract reference, dates, snapshot date, grace period, and available watch metadata. The source link opens the BOAMP notice.

The P8 DECP market ID list is empty because the market is absent from the snapshot. It does not create a synthetic market. A different contract reference in DECP can explain an apparent gap.

## Tables and safety

| Table | Content |
|---|---|
| `boamp_awards` | Parsed or reviewed contract records |
| `boamp_matches` | Exact matches, reference row counts, market UIDs, and statuses |
| `boamp_flags` | P8 indicators with the procurement flag schema |
| `boamp_coverage` | DECP coverage date, grace period, input notice count, supported notice count, and comparison time |

One transaction replaces all four tables. Validation, duplicate contract keys, or SQL failures preserve the previous tables. Each notice, buyer, and contract combination must be unique.

Coverage describes the input sample, not all BOAMP awards. A supported notice can still contain unsupported contracts. Empty output does not establish complete transparency. Review `boamp_coverage` and `boamp_matches` before publication.

## Alerts and reports

Phase 3 enables BOAMP only with `--boamp` or a positive `--boamp-limit`. It also needs `--decp-as-of`:

```bash
uv run python -m diaphanous_lex.phase3 --boamp-limit 200 --decp-as-of 2026-11-14 --watch buyer:12345678901234
```

P8 uses the existing first-run baseline and duplicate prevention. A snapshot date change alone does not create another alert. Buyer watches always apply. Supplier, CPV, and department watches need the corresponding reviewed fields.

A Phase 3 run without BOAMP options excludes stored P8 results from new alerts. It retains the previous BOAMP tables and alert history. Refresh BOAMP explicitly before you use its stored results in a report.

Phase 5 includes available P8 cards for buyers with normalized DECP markets. It shows the BOAMP evidence but no missing DECP source rows. It cannot export a buyer that has no normalized markets.

The default nightly installer does not enable BOAMP. Add the options to its cron entry and supply the correct snapshot coverage date for each run. Neither an exact mismatch nor a P8 alert proves a legal publication failure.
