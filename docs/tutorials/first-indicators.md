# Create your first procurement indicators

This tutorial creates five test contracts, two indicators, and one HTML report. It needs no source download or API key after dependency installation. The example uses test identifiers and contracts, not evidence about real organisations.

## Prepare the environment

Use Python 3.14 or later and uv 0.11.0 or later. Run these commands from the repository root in a POSIX shell:

```bash
uv sync
work=$(mktemp -d)
```

Keep the same shell for all steps. The temporary directory keeps this example separate from your local procurement database.

## Create the test source

Create a Parquet file with five original awards. Three awards share one supplier. The first amount is near the EUR 40,000 services threshold for 2025.

```bash
uv run python - "$work/decp.parquet" <<'PY'
import sys

import duckdb

with duckdb.connect() as connection:
    connection.execute("""
        COPY (
            SELECT 'demo-' || i AS uid,
                '12345678901234' AS acheteur_id,
                CASE WHEN i < 3 THEN '11111111100001'
                    ELSE '22222222200001' END AS titulaire_id,
                'SIRET' AS titulaire_typeIdentifiant,
                CASE WHEN i = 0 THEN 38000.0 ELSE 5000.0 END AS montant,
                NULL::VARCHAR AS montant_anomalie,
                CAST(DATE '2025-01-01' + i * INTERVAL 60 DAYS AS DATE) AS dateNotification,
                'Services' AS type, '12345678' AS codeCPV,
                0 AS modification_id, '71.12B' AS titulaire_activite_code,
                '75' AS acheteur_departement_code,
                'tutorial' AS sourceDataset, 'test contracts' AS sourceFile
            FROM range(5) AS rows(i)
        ) TO ? (FORMAT PARQUET)
    """, [sys.argv[1]])
PY
```

## Load and check the contracts

```bash
uv run python -m diaphanous_lex.decp "$work/decp.parquet" --database "$work/demo.duckdb"
uv run python -m diaphanous_lex.phase1 --database "$work/demo.duckdb"
```

The commands report five source rows, five markets, and two indicators. Read the indicators and check their scores:

```bash
uv run python - "$work/demo.duckdb" <<'PY'
import sys

import duckdb

with duckdb.connect(sys.argv[1], read_only=True) as connection:
    rows = connection.execute(
        "SELECT rule_id, score FROM procurement_flags ORDER BY rule_id"
    ).fetchall()
    assert rows == [("P1", 0.6), ("P2", 0.95)], rows
    print(rows)
PY
```

P1 marks three wins from five eligible buyer markets. P2 marks EUR 38,000, which is 95% of the applicable threshold. The dates are 60 days apart, so P3 does not apply.

## Create the report

```bash
uv run python -m diaphanous_lex.phase5 --database "$work/demo.duckdb" --buyer 12345678901234 --output "$work/case.html"
printf '%s\n' "$work/case.html"
```

Open the displayed path in a browser. Check the supplier graph, the P1 and P2 cards, and their source rows. The source links identify the real dataset, but these test rows do not come from that dataset.

## Next steps

Use the [development and data guide](../how-to/development.md) to load real DECP data. Read the [procurement reference](../reference/procurement.md) before you interpret real indicators. Use the [case report guide](../how-to/phase5-case.md) for source review and publication limits.
