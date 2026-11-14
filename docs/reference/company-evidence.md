# Dated company evidence

Phase 2 accepts reviewed headcount and public executive records through `--company-evidence PATH`. Phase 3 accepts the same option. These records supplement the existing company cache without paid API requests.

## Record format

The file must contain a JSON array. This example uses test identifiers and source paths, not verified facts:

```json
[
  {
    "siren": "111111111",
    "valid_from": "2026-01-01",
    "valid_until": "2026-12-31",
    "source_url": "https://annuaire-entreprises.data.gouv.fr/entreprise/111111111",
    "headcount_max": 9,
    "executive_refs": ["https://data.inpi.fr/test-person-1"]
  }
]
```

| Field | Constraint |
|---|---|
| `siren` | Nine ASCII digits |
| `valid_from`, `valid_until` | Inclusive evidence period, with the end on or after the start |
| `source_url` | HTTPS official source that supports the company facts |
| `headcount_max` | Optional non-negative integer upper bound, not a category code |
| `executive_refs` | Optional list of stable official person identifiers as HTTPS URLs |

Each record needs headcount evidence, an executive reference, or both. Unknown fields cause an error. Source hosts must belong to INPI, Annuaire des Entreprises, HATVP, or the National Assembly. URLs must not contain credentials.

An accepted URL does not prove source content. Verify the company, public role, person identity, and applicable dates before import. Do not use a name, search URL, or company page as a person identifier. Two records must use the same verified person reference before the code can match an executive.

## P5 headcount condition

The award date must fall inside the evidence period. The default rule marks an award of at least EUR 1,000,000 when the headcount upper bound is at most nine. The score is 0.5, not a probability.

Use `--max-headcount` and `--min-contract-eur` to change these limits. Both Phase 2 and Phase 3 accept them. Conflicting applicable headcount values suppress this condition. Missing headcount does not mean zero employees.

This condition supplements the existing recent-creation P5 condition. A market can produce both results with different evidence. Subcontractors or a framework agreement can explain a large award to a small company.

## P7 executive condition

Two different supplier SIRENs must share one verified executive reference and one buyer. Both award dates must fall inside the overlap of the two role periods. The score is 0.5.

This condition supplements the address condition. It does not match people by name or infer bid rotation. It covers normalized single-supplier markets only.

## Storage and replacement

`company_evidence` stores the validated records. A supplied file replaces all records in the same transaction as Phase 2 indicators. An omitted option preserves stored evidence. An explicit empty array clears it.

Invalid records cause an error before company requests. A database error preserves the previous evidence and indicator tables. Successful company cache requests remain separate from that transaction.

The code does not infer historical headcount from current company data. It does not generate reviewed executive or interest records. A live report needs real source review, not the test records above.
