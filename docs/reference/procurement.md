# Procurement tables and rules

This reference describes the implemented procurement rules. Indicators identify patterns for source review, not findings of misconduct. Each score expresses a rule weight or ratio, not a calibrated probability.

Sources: [DECP loader](../../diaphanous_lex/decp.py), [Phase 1](../../diaphanous_lex/phase1.py), [Phase 2](../../diaphanous_lex/phase2.py), and [Phase 3](../../diaphanous_lex/phase3.py).

## Source columns

Phase 0 stores the input schema without a fixed column list. It checks that `uid` exists. The later procurement phases use these consolidated DECP columns:

| Columns | Use |
|---|---|
| `uid`, `modification_id` | Market identity and award or amendment version |
| `acheteur_id`, `acheteur_departement_code` | Buyer identity and department |
| `titulaire_id`, `titulaire_typeIdentifiant` | Supplier identifier and identifier type |
| `montant`, `montant_anomalie` | Amount and source quality marker |
| `dateNotification`, `type`, `codeCPV` | Notification date, contract type, and CPV |
| `titulaire_activite_code` | Supplier NAF for P6 |
| `procedure`, `offresRecues` | Optional source procedure and offer count for P9 |
| `sourceDataset`, `sourceFile` | Source references for Phase 5 report rows |

Phase 1 uses original rows with `modification_id = 0`. It does not select the amount from `donneesActuelles`. The amendment identifier, not an amendment date, determines the last amendment for P4.

## Normalized markets

`decp_markets` contains one row for every distinct source `uid`.

| Field | Meaning |
|---|---|
| `uid` | Source market identifier |
| `buyer_id` | Buyer identifier when every original row agrees and none is null |
| `notification_date` | Award date when every original row agrees and none is null |
| `contract_type` | Contract type when every original row agrees and none is null |
| `cpv` | CPV when every original row agrees and none is null |
| `amount_eur` | Original amount when every original row agrees, none is null, and no amount anomaly exists |
| `supplier_ids` | Sorted distinct non-null original supplier identifiers |
| `supplier_id` | Single supplier when every original row agrees and uses identifier type `SIRET` |
| `base_rows` | Number of original source rows |

An amendment-only market remains in the table with `base_rows = 0` and null award fields. Conflicting or missing fields become null independently. A shared-supplier market retains its total amount but has no single `supplier_id`.

Rules that need a valid field exclude null values through their own conditions. Not every rule has the same eligibility checks. Do not treat the normalized table as a list of fully validated contracts.

## Dated thresholds

Phase 1 replaces `procurement_thresholds` with these code-defined values. Dates use inclusive `valid_from` and exclusive `valid_until` boundaries. A null end date has no upper boundary.

| `contract_type` | From | Until | `amount_eur` |
|---|---|---|---|
| `Services` | 2022-01-01 | 2026-04-01 | 40000 |
| `Fournitures` | 2022-01-01 | 2026-04-01 | 40000 |
| `Services` | 2026-04-01 | None | 60000 |
| `Fournitures` | 2026-04-01 | None | 60000 |
| `Travaux` | 2026-01-01 | None | 100000 |

P2 and P3 have no threshold coverage for works before 2026 or unknown contract types. These values describe implementation, not a complete legal reference. Verify the applicable law and contract scope before publication.

## Rule conditions

### P1: supplier concentration

Count normalized single-supplier markets per buyer, supplier, and calendar year from 2022. Both buyer and supplier identifiers must contain 14 ASCII digits. An amount is not necessary.

Flag a supplier with at least three wins, at least five eligible buyer markets, and a share of at least 50%. The denominator excludes shared-supplier markets and invalid supplier identifiers. The score is the win share, rounded to three decimal places.

### P2: amount near a threshold

Use a valid buyer SIRET, a positive finite original amount, and the threshold for the notification date. Flag amounts from 90% inclusive to 100% exclusive of that threshold. Shared-supplier markets can qualify.

The score is the amount divided by the threshold, rounded to three decimal places.

### P3: related awards within 30 days

Use the P2 eligibility conditions plus a single supplier SIRET and an eight-digit CPV. Each award amount must be below its threshold. Group by buyer, supplier, CPV, and threshold amount.

For each award date, include that date and the previous 30 days. Flag at least two markets with a combined amount at or above the threshold. Emit one result per group and date. Windows on different dates can overlap.

The score is `min(round(total_eur / threshold_eur - 0.5, 3), 1)`.

### P4: amendment increase

Compare a positive original amount with the greatest positive `modification_id`. All rows for that version must agree on a non-null amount and have no amount anomaly. Flag a finite amended amount at least 1.5 times the original.

The score is the relative increase, rounded to three decimal places and capped at one. P4 can include shared-supplier markets.

### P5: recent company creation

Join the normalized single supplier to `supplier_cache` on its first nine digits. Flag a positive original amount when notification falls from company creation through day 364 inclusive. A separate size condition uses [dated headcount evidence](company-evidence.md), not an estimate from current company size.

The score is `round(1 - age_days / 365.0, 3)`.

### P6: rare NAF–CPV pair

Use one consistent original NAF code, an exact `NAFREV2` and CPV table match, and a positive amount. The market must have a single supplier SIRET. That supplier must already have a Phase 1 indicator.

The historical share must exceed zero and be at most 0.01. The pair needs at least five markets. The NAF group needs at least 100 markets across the supplied table.

The score is `round(1 - historical_share, 3)`. A missing pair does not produce an indicator. The table derives from DECP, so this rule is not an independent sector check.

### P7: shared registered address

Group cached single suppliers by buyer and address hash. Flag at least two distinct SIRENs with the same hash. The buyer identifier must contain 14 ASCII digits.

The score is `min(0.5 + (company_count - 2) * 0.1, 1)`. This rule has no date window. A common office can explain the match.

### P8: BOAMP snapshot gap

The optional [BOAMP comparison](boamp.md) uses exact buyer and contract references. It flags an unmatched award only after a configurable grace period. It excludes ambiguous matches and awards before 2022.

P8 has its own `boamp_flags` table. Its evidence identifies the source notice and the dated DECP snapshot. Its DECP market ID list is empty.

### P9: stated absence of competition

Flag an original procedure that states no publicity or competition before the award, or an original offer count of zero or one. Each condition needs consistent, non-null values across all original rows. The rule accepts the three exact DECP labels that start with `Marché passé`, `Marché négocié`, or `Marché public négocié`.

Each label must end with `sans publicité ni mise en concurrence préalable`. The score is 0.5. Unknown labels and adapted or negotiated procedures with competition do not qualify through the procedure condition. A consistent offer count can still qualify independently. Missing fields and negative offer counts do not qualify. Legal exceptions can explain the result.

P7 also supports [verified executive references](company-evidence.md) with overlapping role periods.

## Indicator fields

Both `procurement_flags` and `phase2_flags` use these fields:

| Field | Meaning |
|---|---|
| `rule_id` | P1 to P3 and P9, or P4 to P7 |
| `score` | Rule score |
| `buyer_id` | Buyer when available |
| `supplier_id` | Single supplier when available, null for P7 |
| `uids` | List of source market IDs |
| `evidence` | JSON rule inputs and relevant references |
| `source_url` | Consolidated DECP dataset URL |

## Company cache and NAF–CPV table

`supplier_cache` stores `siren`, `created`, `address`, and `fetched_at`. The `address` field stores a SHA-256 hash, not a raw address. The hash input combines the commune code and the uppercase address with normalized spaces.

Only suppliers with Phase 1 indicators enter the request queue. Requests use exact SIREN matches and cache absent companies with null values. Entries become eligible for refresh after 30 days, subject to the request limit.

P5 and P7 read all available cache entries, not only fresh entries. A zero request limit can therefore use old company data. The cache stores no executive names, raw addresses, or headcount. A separate reviewed evidence table can store headcount bounds and official executive references.

`naf_cpv_probabilities` contains `activite_nomenclature`, `activite_code`, `cpv`, `score`, `nb_marches`, and calculated `total_markets`. Phase 2 replaces this table from the CSV.

## Alert state

| Table | Purpose |
|---|---|
| `watchlists` | Persistent selector kind and value pairs |
| `seen_flags` | Global indicator fingerprints across all watches |
| `alert_state` | Marker for baseline completion |
| `alerts` | Historical matches, evidence, source links, and creation times |

A fingerprint hashes the rule ID, buyer, supplier, sorted market IDs, and evidence. For P8, the fingerprint excludes `decp_as_of` to prevent repeated alerts from date changes alone. It does not include the score or source URL. A change to either field alone does not create an alert.

The first alert run saves the baseline without alerts. Later runs store previously unseen matches and then mark all current indicators as seen. A removed indicator that returns unchanged does not alert again.

Each alert has a unique watch kind, watch value, and fingerprint combination. RSS export includes at most 100 alerts per watch. Phase 3 compares indicator results, not a row-level source change log.

## Update boundaries

Phase 0 and Phase 1 each replace their output tables in a transaction. Phase 2 commits cache updates before it replaces the probability and indicator tables in a separate transaction. An error can retain successful cache updates without new Phase 2 indicators.

Phase 3 runs these steps separately, then commits alert changes before file export. It has no transaction across the complete pipeline. See the [data explanation](../explanation/data-and-evidence.md) and [nightly guide](../how-to/nightly-alerts.md) for operational limits.
