# Create a procurement case report

## Prepare the data

Run Phase 0 and Phase 1 first. Run Phase 2 to include P4 to P7. Run Phase 4 to include available I3 company links. Run the optional [BOAMP comparison](../reference/boamp.md) to include P8 snapshot gap cards. The report uses local tables and makes no API requests.

## Export one case

This example uses a buyer from the local DECP snapshot:

```bash
uv run python -m diaphanous_lex.phase5 --buyer 20009461300011 --output reports/case.html
```

Open `reports/case.html` in a browser. The file needs no server, JavaScript, or external assets. It includes an amounts histogram with native meters and a data table. Use `--database` to select another DuckDB file. Use a different `--buyer` SIRET to select another case.

## Present the evidence

1. Read the warning at the start of the report. Do not describe an indicator as proof of wrongdoing.
2. Check the buyer summary and date range. Each normalized market contributes its amount once, even when several suppliers share it.
3. Read the supplier graph and its data table. Lines count distinct markets, not supplier spend.
4. Open a rule card and compare its score, market IDs, and source rows. Follow the source link and verify the original contract documents.
5. If the graph shows a register link, open the I3 card. Verify the exact SIREN and retain the warning about company identity.
6. Record alternative explanations before publication. A framework agreement, a specialist supplier, or a source gap can explain the pattern.

In the local snapshot checked on 2026-11-14, this buyer has 23 normalized markets. Their dates span 2022-10-24 to 2026-03-11. Known positive original amounts total EUR 5,069,807.87. The report shows three P1 indicators and one I3 company link. These counts describe the loaded data, not an independent investigation. New source data can change the example.

## Review the new evidence views

The histogram groups original award amounts by calendar year and applicable threshold. Each band spans 10% of that threshold. The last band contains amounts at or above 200%. Missing, non-positive, non-finite, and uncovered amounts do not enter the histogram.

P8 cards also work for buyers with no normalized DECP markets. Their report shows zero markets and the BOAMP evidence, not synthetic DECP rows. An unknown buyer with no markets or indicators still causes an error.

Relevant reviewed I1 and I2 links appear as cards and an amendment timeline. The report selects them through exact supplier SIRENs or registered organisation identities. It does not infer a link from a shared name. A report without reviewed links states that limit.

## Control report size

The default report shows up to 12 suppliers, 20 evidence cards, and 100 source rows per card. Increase the limits when you need more context:

```bash
uv run python -m diaphanous_lex.phase5 --buyer 20009461300011 --max-suppliers 30 --max-cards 50 --max-rows 250
```

The report displays its limits. Card limits can hide rules, so check the total indicator count. The report keeps complete rule evidence and market references for each displayed card. Source rows belong only to the selected buyer. Other buyers can appear in an I3 rule record because the company link covers several markets.

The graph omits supplier IDs that do not use the SIRET format. A shared market counts once for each supplier in the graph. Do not sum graph counts to get the buyer market count. An absent register link does not establish absence from the register.

## Keep the result local

The command reads the database without changes. It replaces the report only after a successful export. Generated reports stay outside version control. Review the data before you share the HTML file. This command does not change the nightly schedule or add influence alerts.
