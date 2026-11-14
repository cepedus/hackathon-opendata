"""Build market rows and procurement indicators P1 to P3."""

import argparse
from pathlib import Path

import duckdb

SOURCE = "https://www.data.gouv.fr/datasets/donnees-essentielles-de-la-commande-publique-consolidees-format-tabulaire"

THRESHOLDS = """
CREATE OR REPLACE TABLE procurement_thresholds (
    contract_type VARCHAR, valid_from DATE, valid_until DATE, amount_eur DECIMAL(12, 2),
    PRIMARY KEY (contract_type, valid_from)
);
INSERT INTO procurement_thresholds VALUES
    ('Services', '2022-01-01', '2026-04-01', 40000),
    ('Fournitures', '2022-01-01', '2026-04-01', 40000),
    ('Services', '2026-04-01', NULL, 60000),
    ('Fournitures', '2026-04-01', NULL, 60000),
    ('Travaux', '2026-01-01', NULL, 100000);
"""

MARKETS = """
CREATE OR REPLACE TABLE decp_markets AS
WITH base AS (
    SELECT uid,
        count(*) AS base_rows,
        CASE WHEN count(DISTINCT acheteur_id) = 1 AND count(acheteur_id) = count(*)
            THEN min(acheteur_id) END AS buyer_id,
        CASE WHEN count(DISTINCT dateNotification) = 1 AND count(dateNotification) = count(*)
            THEN min(dateNotification) END AS notification_date,
        CASE WHEN count(DISTINCT type) = 1 AND count(type) = count(*)
            THEN min(type) END AS contract_type,
        CASE WHEN count(DISTINCT codeCPV) = 1 AND count(codeCPV) = count(*)
            THEN min(codeCPV) END AS cpv,
        CASE WHEN count(DISTINCT montant) = 1 AND count(montant) = count(*)
            AND count(montant_anomalie) = 0 THEN min(montant) END AS amount_eur,
        list_sort(list(DISTINCT titulaire_id) FILTER (WHERE titulaire_id IS NOT NULL)) AS supplier_ids,
        CASE WHEN count(DISTINCT titulaire_id) = 1 AND count(titulaire_id) = count(*)
            AND bool_and(coalesce(titulaire_typeIdentifiant = 'SIRET', false))
            THEN min(titulaire_id) END AS supplier_id
    FROM decp_raw WHERE modification_id = 0 GROUP BY uid
)
SELECT u.uid, b.buyer_id, b.notification_date, b.contract_type, b.cpv, b.amount_eur,
    b.supplier_ids, b.supplier_id, coalesce(b.base_rows, 0) AS base_rows
FROM (SELECT DISTINCT uid FROM decp_raw) u LEFT JOIN base b USING (uid);
"""

ELIGIBLE = """
SELECT m.*, t.amount_eur AS threshold_eur
FROM decp_markets m JOIN procurement_thresholds t
    ON m.contract_type = t.contract_type AND m.notification_date >= t.valid_from
    AND (t.valid_until IS NULL OR m.notification_date < t.valid_until)
WHERE regexp_full_match(m.buyer_id, '[0-9]{14}')
    AND m.amount_eur > 0 AND isfinite(m.amount_eur)
"""

P1 = f"""
SELECT 'P1' AS rule_id, round(wins::DOUBLE / buyer_contracts, 3) AS score,
    buyer_id, supplier_id, uids,
    to_json(struct_pack(year := year, wins := wins, buyer_contracts := buyer_contracts)) AS evidence,
    '{SOURCE}' AS source_url
FROM (
    SELECT *, sum(wins) OVER (PARTITION BY buyer_id, year) AS buyer_contracts
    FROM (
        SELECT buyer_id, supplier_id, year(notification_date) AS year,
            count(*) AS wins, list(uid ORDER BY uid) AS uids
        FROM decp_markets
        WHERE regexp_full_match(buyer_id, '[0-9]{{14}}')
            AND regexp_full_match(supplier_id, '[0-9]{{14}}')
            AND notification_date >= '2022-01-01'
        GROUP BY buyer_id, supplier_id, year(notification_date)
    ) counts
) totals
WHERE wins >= 3 AND buyer_contracts >= 5 AND wins::DOUBLE / buyer_contracts >= 0.5
"""

P2 = f"""
SELECT 'P2' AS rule_id, round(m.amount_eur::DOUBLE / m.threshold_eur::DOUBLE, 3) AS score,
    m.buyer_id, m.supplier_id, [m.uid] AS uids,
    to_json(struct_pack(amount_eur := m.amount_eur, threshold_eur := m.threshold_eur,
        notification_date := m.notification_date, contract_type := m.contract_type)) AS evidence,
    '{SOURCE}' AS source_url
FROM ({ELIGIBLE}) m
WHERE m.amount_eur >= m.threshold_eur * 0.9 AND m.amount_eur < m.threshold_eur
"""

P3 = f"""
SELECT 'P3' AS rule_id, least(round(total_eur::DOUBLE / threshold_eur::DOUBLE - 0.5, 3), 1) AS score,
    buyer_id, supplier_id, uids,
    to_json(struct_pack(cpv := cpv, total_eur := total_eur, threshold_eur := threshold_eur,
        notification_date := notification_date, window_days := 30)) AS evidence,
    '{SOURCE}' AS source_url
FROM (
    SELECT *,
        sum(amount_eur) OVER window_30 AS total_eur,
        count(*) OVER window_30 AS market_count,
        list_sort(list(uid) OVER window_30) AS uids,
        row_number() OVER (PARTITION BY buyer_id, supplier_id, cpv, threshold_eur, notification_date
            ORDER BY uid DESC) AS day_rank
    FROM ({ELIGIBLE}) eligible
    WHERE amount_eur < threshold_eur
        AND regexp_full_match(supplier_id, '[0-9]{{14}}')
        AND regexp_full_match(cpv, '[0-9]{{8}}')
    WINDOW window_30 AS (PARTITION BY buyer_id, supplier_id, cpv, threshold_eur
        ORDER BY notification_date RANGE BETWEEN INTERVAL 30 DAYS PRECEDING AND CURRENT ROW)
) windows
WHERE day_rank = 1 AND market_count >= 2 AND total_eur >= threshold_eur
"""


P9 = f"""
SELECT 'P9' AS rule_id, 0.5::DOUBLE AS score, m.buyer_id, m.supplier_id, [m.uid] AS uids,
    to_json(struct_pack(procedure := p.procedure, offers_received := p.offers_received,
        note := 'No competition or at most one offer stated in the source. Legal exceptions can apply.')) AS evidence,
    '{SOURCE}' AS source_url
FROM decp_markets m JOIN (
    SELECT uid,
        CASE WHEN count(PROCEDURE_COLUMN) = count(*) AND count(DISTINCT PROCEDURE_COLUMN) = 1
            THEN min(PROCEDURE_COLUMN) END AS procedure,
        CASE WHEN count(OFFERS_COLUMN) = count(*) AND count(DISTINCT OFFERS_COLUMN) = 1
            THEN min(OFFERS_COLUMN) END AS offers_received
    FROM decp_raw WHERE modification_id = 0 GROUP BY uid
) p USING (uid)
WHERE (p.procedure IN (
    'Marché passé sans publicité ni mise en concurrence préalable',
    'Marché négocié sans publicité ni mise en concurrence préalable',
    'Marché public négocié sans publicité ni mise en concurrence préalable')
    OR p.offers_received IN (0, 1))
    AND regexp_full_match(m.buyer_id, '[0-9]{{14}}')
"""


def build_phase1(database: Path) -> tuple[int, int]:
    """Replace market, threshold, and flag tables in one transaction.

    Returns:
        The market count and the flag count.
    """
    with duckdb.connect(str(database)) as connection:
        columns = {row[0] for row in connection.execute("DESCRIBE decp_raw").fetchall()}
        p9 = P9.replace("PROCEDURE_COLUMN", "procedure" if "procedure" in columns else "NULL::VARCHAR")
        p9 = p9.replace("OFFERS_COLUMN", "offresRecues" if "offresRecues" in columns else "NULL::INTEGER")
        rules = [P1, P2, P3, p9]
        connection.execute("BEGIN")
        try:
            connection.execute(THRESHOLDS)
            connection.execute(MARKETS)
            connection.execute("CREATE OR REPLACE TABLE procurement_flags AS " + " UNION ALL ".join(rules))
            counts = connection.execute(
                "SELECT (SELECT count(*) FROM decp_markets), count(*) FROM procurement_flags"
            ).fetchall()[0]
            connection.execute("COMMIT")
        except Exception:
            connection.execute("ROLLBACK")
            raise
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build procurement market rows and indicators.")
    parser.add_argument("--database", type=Path, default=Path("decp.duckdb"), help="DuckDB file with decp_raw")
    args = parser.parse_args()
    markets, flags = build_phase1(args.database)
    print(f"Built {markets} markets and {flags} indicators in {args.database}")
