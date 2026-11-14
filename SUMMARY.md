# Balise: Executive summary

**Purpose:** Help NGOs and anti-corruption agencies select, examine, and monitor French public procurement records.
**Evidence date:** 14 November 2026.

## Target, problem, and solution

Public contracts, company records, award notices, and public registers sit in separate sources.
Review teams cannot manually examine every award, supplier connection, and amendment.
They need visibility across those records and a way to monitor changes at scale.

**Balise is a proposed dashboard and alert platform that directs review teams toward records that need closer examination.**
The product combines contract analysis, saved watches, and source evidence.
It supports investigation decisions, not automated accusations.
The presentation uses Balise as the product name. The Python package remains `diaphanous_lex`.

## Product and method

The proposed dashboard will let teams examine buyers, suppliers, contracts, and indicators together.
Users can define watches by buyer, company, department, or contract category.
Each indicator carries a rule identifier, score, market references, evidence fields, and public source links.

The method connects DECP contracts, BOAMP notices, company data, HATVP register records, and Assembly data.
It uses exact SIRET and SIREN identifiers, separates original awards from amendments, and applies dated rule conditions.
Procurement rules examine supplier concentration, threshold patterns, related awards, amount increases, supplier profiles, shared connections, publication gaps, and competition statements.
Links to actions and declared interests need reviewed public references, not similar names or a shared topic alone.

## Current position

A local prototype provides analysis, saved watches, local RSS files, and HTML case reports.
The first alert run saves a baseline. Later runs identify new or changed procurement indicators without duplicate alerts for unchanged results.
Nightly refresh needs a separate cron installation.
The dashboard and external alert delivery do not exist yet.

The completed run processed **1,897,156 normalized market records**.
The company cache grew from 25 to **1,996 records** after 2,000 company requests. There were 29 failed requests.
Hémicycle cost was **3,999 credits**, below the 5,000-credit limit.
The sample targets existing indicators and is not representative of all suppliers.

BOAMP comparison covered 200 notices. Of these, 83 contained usable contract references in the supported format.

## Case: buyer 20009461300011

The case contains **23 normalized market records** and **nine supplier companies**, with award dates from 24 October 2022 to 11 March 2026.
Positive original award amounts total **€5,069,807.87**. The report does not verify actual expenditure.
The cache contains creation dates and address hashes for all nine supplier companies.

The report contains five indicators:

- **Three P1 concentration indicators.** One supplier appears in all eight recorded awards for 2022. Two others each appear in three of six for 2023.
- **One P9 procedure indicator.** A €49,923.80 award dated 24 July 2025 declares no publicity or competition. Legal exceptions can apply.
- **One I3 register connection.** A supplier SIREN matches a HATVP register entry. This establishes company identity, not influence over an award.

Similar source references share dates, amounts, and suppliers across publications.
Verify whether they represent separate awards or duplicate publications before accepting the counts, value total, or concentration figures.
The report contains no reviewed I1 or I2 links for these suppliers.
It does not establish a connection between procurement decisions and parliamentary activity.

**Conclusion:** The case supports a focused document review, not an accusation or a conclusion that no concerns exist.
First verify contract identity. Then check the justification for the non-competitive award and the reasons for repeat supplier selection.
Scores are rule weights, not probabilities. Missing indicators do not prove absent interests or complete source coverage.

## Next steps

First deliver and test a dashboard pilot with an NGO or anti-corruption agency.
Assess time to source evidence, alert relevance, and the clarity of the next review step.

After a working first release, add and test these proposed features:

1. **External alerts:** email and webhook delivery.
2. **Investigation plans and scopes:** automatic drafts that reviewers can edit and approve.
3. **Investigation tracking:** tasks, owners, evidence, notes, and progress.
4. **Feedback loop, later:** reviewer decisions, supporting evidence, and rule checks against reviewed outcomes.

Drafts and findings need human review. Retain evidence and reasons for confirmed, rejected, or unresolved findings.

## Sources

- [Project README](README.md): technical scope, principles, and source boundaries.
- [Product deck](deck/deck.mdx): audience, product vision, and proposed roadmap.
- [Case report](reports/case.html): buyer indicators and source rows.
- [Run ledger](reports/extended-run.json): request counts, failures, and credit costs.
- [Evidence limits](docs/explanation/data-and-evidence.md): interpretation and coverage conditions.
