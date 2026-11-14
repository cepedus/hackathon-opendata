# Docs Log

Append-only. Newest entry at the bottom. Don't edit or delete past entries —
if something in an old entry turns out wrong, add a new entry correcting it.

Format: `## [YYYY-MM-DD] <ingest|edit|lint> | <title>`

Query the history without opening the file: `grep "^## \[" docs/log.md | tail -20`

---

## [2026-11-14] ingest | Phase 4 evidence

Add the Phase 4 command, evidence fields, source gaps, and confidence limits. Link the reference from the index and README.

## [2026-11-14] ingest | Phase 5 case report

Add the local report command, worked buyer example, and review steps. Document display limits and source checks.

## [2026-11-14] ingest | Procurement and operations documentation

Add a tutorial with test contracts and an executable result check. Add development and nightly alert guides, a complete command reference, and a procurement table and rule reference. Explain data flow, update boundaries, identity links, and evidence limits.

Use source modules, command parsers, tests, and the nightly installer as the reference material. Update the index and README links. Correct the README status and distinguish the proposed architecture from the current implementation.

## [2026-11-14] ingest | BOAMP matching and P8

Document the official BOAMP source, bounded API fetch, local records, exact references, and snapshot coverage. Add the 60-day default grace period, match statuses, P8 alert behavior, and report limits. Update the command reference, nightly guide, case guide, data explanation, index, and README.

## [2026-11-14] ingest | Review fixes and remaining rule support

Document the P3 partition fix, strict supplier identifier checks, and P8-only reports. Add the native amounts histogram, P9 conditions, dated headcount bounds, and verified executive references. Explain offline influence updates, evidence preservation, and the reviewed report timeline.

Live I1/I2 and company-role evidence still needs verified source records. Tests contain marked examples, not production facts.

## [2026-11-14] ingest | Project and case slides

Add 12 deckx slides under `deck/` with the completed run, buyer indicators, source identity concerns, and evidence limits.
Keep database totals separate from buyer results.
Document HTML builds, PDF export, and the executable MDX and source figure checks in `deck/README.md`.
PDF export needs Chrome, which the current environment does not contain.
Browser layout checks remain incomplete because the environment blocks the Firefox control server and subprocesses.

## [2026-11-14] edit | Platform analysis and alert slides

Reframe the deck around the README platform vision rather than a completed run or buyer case.
Present procurement rules, company links, saved watches, RSS alerts, evidence reports, and trust boundaries.
Separate current prototype functions from proposed web access and delivery features.
Remove run metrics and buyer findings, retain one dark palette, and update the executable content checks.
The deck no longer needs local report artifacts for verification.

## [2026-11-14] edit | Audience, problem, solution, and later features

Reorder the slides as Target > Problem > Solution for NGOs and anti-corruption agencies.
Present limited visibility and analysis at scale as the problem, with a dashboard and alert platform as the product.
Place connectors and rules after the product explanation.
Separate the current prototype from a proposed dashboard pilot.
Place external alerts, editable automatic investigation drafts, investigation tracking, and a later feedback loop after the first working release.
Add checks for the story order, release gate, and human review conditions.

## [2026-11-14] ingest | Balise executive summary

Add `SUMMARY.md` with the target users, problem, product vision, current prototype, and proposed investigation support features.
Describe the completed run and buyer case separately from the product proposal.
State the five case indicators, duplicate publication concern, source limits, and document review priorities.
Link the summary from the documentation index.
