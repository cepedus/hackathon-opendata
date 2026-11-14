# Data flow and evidence limits

## One local database, separate phases

The implementation uses flat Python modules, DuckDB tables, and local output files. It has no application server or entity graph service. The directory tree in the README describes a possible future structure, not the current package.

```text
DECP Parquet
    -> decp.py: decp_raw
    -> phase1.py: decp_markets + procurement_thresholds + procurement_flags
    -> phase2.py: supplier_cache + naf_cpv_probabilities + phase2_flags
    -> boamp.py: optional exact award comparison -> boamp_flags
    -> phase3.py: saved watches + alert history -> local RSS files

Hémicycle + reviewed local evidence
    -> phase4.py: influence source tables + influence_flags + influence_coverage

Local procurement tables + optional Phase 2 and Phase 4 tables
    -> phase5.py: one buyer HTML report
```

Phase 3 also runs the procurement source load and both rule phases. Optional BOAMP comparison adds P8 snapshot gap indicators after a publication grace period. It does not refresh influence data. Phase 5 reads local tables and needs no network access.

Each phase has its own update boundary. A failed Phase 3 run can leave newer source tables beside older rule tables. A later report can also combine procurement data with influence data from an earlier run.

The report creation date does not establish source freshness. Check load history and Phase 4 coverage before you compare results. See the [procurement reference](../reference/procurement.md) for transaction boundaries.

## Why one market row matters

A DECP market can have several suppliers and amendments. A raw row count can therefore overstate the number of contracts. A raw sum can count the same amount more than once or mix award and amendment amounts.

Phase 1 retains one row per `uid` and uses original awards for the amount. It does not divide a shared award amount among suppliers. Conflicting fields become null instead of an arbitrary selected value.

This choice preserves the distinction between a known value and an unknown value. It also limits rule coverage. For example, P1 counts only single-supplier markets, while P2 can include a shared award with a known amount.

The supplier graph counts distinct markets for each supplier, not supplier revenue. A shared market can count once for each supplier. Do not sum the graph counts to estimate the buyer market count.

## Why SIREN and SIRET have different roles

A SIRET identifies an establishment with 14 digits. Its first nine digits form the company SIREN. Procurement rules retain establishment identifiers when available. Company enrichment and I3 use SIREN for company identity.

An exact company identifier supports an identity link. It does not establish a relationship between people, a policy decision, or misconduct. The implementation does not match people by name. Executive links need exact reviewed official person references and overlapping role periods.

## What an indicator establishes

An indicator records a rule result with market references and source evidence. It does not determine whether a contract is lawful. Repeated awards can reflect a framework agreement or a specialist supplier.

P2 and P3 compare amounts with a limited dated threshold table. Contract scope, renewals, source errors, and legal exceptions need human review. An amount near a threshold alone does not establish unlawful contract division.

P6 uses a table from the same DECP source as the awards. It measures a rare recorded pair, not an independent assessment of supplier competence. P7 compares address hashes, which can match companies at a common office.

Company cache coverage depends on earlier indicators, request limits, and source responses. Influence coverage depends on bounded API samples and reviewed evidence. Missing data can prevent a rule result.

## Influence evidence is separate

I1 shows time overlap on an exact reviewed text reference. I2 links an amendment author, a declared company interest, and an exact company citation. I3 links a supplier and a register organisation through an exact SIREN.

These links do not prove influence or a conflict of interest. I3 confidence describes company identity only. Votes remain source evidence without an inferred amendment link.

The nightly job does not publish influence alerts. The HTML report displays available I3 links, P8 snapshot gaps, and reviewed I1 and I2 links for the buyer suppliers. Read the [Phase 4 reference](../reference/phase4.md) for the exact conditions.

## What an alert means

Phase 3 compares rule results, not every source row. Its first run saves a baseline, so existing indicators do not create alerts. Later runs alert only on previously unseen indicator fingerprints that match saved watches.

A changed evidence record can produce a new alert for an old contract. A new watch does not replay known indicators. No alert does not establish that no contract changed.

## Evidence before publication

Source dataset links identify provenance, but they do not replace original contract documents. Verify the rule inputs, source dates, contract scope, and alternative explanations. Reports and feeds contain public-source data that still needs review before distribution.

No indicator does not prove an absence of risk or interests. Source omissions, shared awards, invalid fields, and sample limits all affect coverage. Use the [case report guide](../how-to/phase5-case.md) for a structured review.
