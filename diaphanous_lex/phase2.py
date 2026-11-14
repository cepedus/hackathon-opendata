"""Enrich selected suppliers and build procurement indicators P4 to P7."""

import argparse
import hashlib
import json
import shutil
import tempfile
import time
from datetime import date
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

import duckdb
from pydantic import TypeAdapter

from diaphanous_lex.company_evidence import CompanyEvidence
from diaphanous_lex.conf import AppSecrets
from diaphanous_lex.decp import DATASET
from diaphanous_lex.phase1 import SOURCE

COMPANIES = "https://api.hemicycle.ai/v1/entreprises"


def download_probabilities(target: Path) -> Path:
    """Download the current NAF and CPV table without replacing a valid file on failure.

    Returns:
        The local CSV path.

    Raises:
        ValueError: The dataset lacks a valid NAF and CPV table.
    """
    with urlopen(Request(DATASET, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as response:
        matches = [
            r
            for r in json.load(response)["resources"]
            if r.get("title") == "probabilites-naf-cpv.csv" and r.get("format") == "csv"
        ]
    if len(matches) != 1:
        raise ValueError("Expected one NAF and CPV resource")
    resource = matches[0]
    url = resource["url"]
    location = urlsplit(url)
    if location.scheme != "https" or location.hostname != "static.data.gouv.fr" or location.port is not None:
        raise ValueError("Invalid NAF and CPV resource URL")
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=f".{target.name}.", delete=False) as output:
        temporary = Path(output.name)
    try:
        with (
            urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as response,
            temporary.open("wb") as output,
        ):
            shutil.copyfileobj(response, output)
        if temporary.stat().st_size != resource["filesize"]:
            raise ValueError("Incomplete NAF and CPV download")
        with duckdb.connect() as connection:
            result = connection.execute("SELECT * FROM read_csv(?, all_varchar = true)", [str(temporary)])
            columns = {column[0] for column in result.description}
            if not {"activite_nomenclature", "activite_code", "cpv", "score", "nb_marches"} <= columns:
                raise ValueError("Invalid NAF and CPV columns")
            count = connection.execute(
                "SELECT count(*) FROM read_csv(?, all_varchar = true)", [str(temporary)]
            ).fetchall()[0][0]
            if count == 0:
                raise ValueError("Empty NAF and CPV table")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def fetch_company(siren: str) -> tuple[date | None, str | None]:
    """Get the date of creation and the registered address hash for one SIREN.

    Returns:
        The date and address, or empty values if the company is absent.

    Raises:
        ValueError: The API returns invalid company data.
    """
    if len(siren) != 9 or not siren.isascii() or not siren.isdigit():
        raise ValueError("Invalid SIREN")
    url = f"{COMPANIES}?{urlencode({'q': siren})}"
    headers = {
        "Authorization": f"Bearer {AppSecrets().hemicycle_api_key}",
        "Hemicycle-Version": "2026-10-01",
    }
    with urlopen(Request(url, headers=headers), timeout=10) as response:
        results = json.load(response)["entreprises"]
    if not isinstance(results, list):
        raise ValueError("Invalid company response")
    company = next((item for item in results if isinstance(item, dict) and item.get("siren") == siren), None)
    if company is None:
        return None, None
    created = company.get("date_creation")
    if created is not None and not isinstance(created, str):
        raise ValueError("Invalid company creation date")
    start = date.fromisoformat(created) if created else None
    office = company.get("siege")
    if office is not None and not isinstance(office, dict):
        raise ValueError("Invalid registered address")
    address = office.get("adresse") if office else None
    if address is not None and not isinstance(address, str):
        raise ValueError("Invalid registered address")
    code = office.get("commune") if office else None
    if code is not None and (not isinstance(code, str) or len(code) != 5 or not code.isascii()):
        raise ValueError("Invalid commune code")
    # The cache stores a hash because some registered addresses are homes.
    key = f"{code}:{' '.join(address.upper().split())}" if address and code else None
    return start, hashlib.sha256(key.encode()).hexdigest() if key else None


P4 = f"""
SELECT 'P4' AS rule_id, least(round(latest.amount_eur / m.amount_eur - 1, 3), 1) AS score,
    m.buyer_id, m.supplier_id, [m.uid] AS uids,
    to_json(struct_pack(original_eur := m.amount_eur, amended_eur := latest.amount_eur,
        modification_id := latest.modification_id)) AS evidence, '{SOURCE}' AS source_url
FROM decp_markets m JOIN (
    SELECT uid, modification_id, min(montant) AS amount_eur
    FROM decp_raw
    WHERE modification_id > 0
        AND modification_id = (SELECT max(modification_id) FROM decp_raw r WHERE r.uid = decp_raw.uid)
    GROUP BY uid, modification_id
    HAVING count(DISTINCT montant) = 1 AND count(montant) = count(*)
        AND count(montant_anomalie) = 0
) latest USING (uid)
WHERE m.amount_eur > 0 AND isfinite(latest.amount_eur)
    AND latest.amount_eur >= m.amount_eur * 1.5
"""

P5 = f"""
SELECT 'P5' AS rule_id, round(1 - date_diff('day', c.created, m.notification_date) / 365.0, 3) AS score,
    m.buyer_id, m.supplier_id, [m.uid] AS uids,
    to_json(struct_pack(created := c.created, notification_date := m.notification_date,
        company_url := 'https://annuaire-entreprises.data.gouv.fr/entreprise/' || c.siren)) AS evidence,
    '{SOURCE}' AS source_url
FROM decp_markets m JOIN supplier_cache c ON left(m.supplier_id, 9) = c.siren
WHERE m.notification_date >= c.created AND m.notification_date < c.created + INTERVAL 365 DAYS
    AND m.amount_eur > 0
"""

P6 = f"""
SELECT 'P6' AS rule_id, round(1 - p.score, 3) AS score,
    m.buyer_id, m.supplier_id, [m.uid] AS uids,
    to_json(struct_pack(naf := a.naf, cpv := m.cpv, historical_share := p.score,
        sample_size := p.nb_marches, table_url := '{SOURCE}')) AS evidence,
    '{SOURCE}' AS source_url
FROM decp_markets m
JOIN (
    SELECT uid, min(titulaire_activite_code) AS naf FROM decp_raw
    WHERE modification_id = 0 GROUP BY uid
    HAVING count(DISTINCT titulaire_activite_code) = 1
        AND count(titulaire_activite_code) = count(*)
) a USING (uid)
JOIN naf_cpv_probabilities p ON p.activite_nomenclature = 'NAFREV2'
    AND p.activite_code = a.naf AND p.cpv = m.cpv
WHERE p.score > 0 AND p.score <= 0.01 AND p.nb_marches >= 5
    AND p.total_markets >= 100 AND m.amount_eur > 0
    AND regexp_full_match(m.supplier_id, '[0-9]{{14}}')
    AND EXISTS (SELECT 1 FROM procurement_flags f WHERE f.supplier_id = m.supplier_id)
"""

P7 = f"""
SELECT 'P7' AS rule_id, least(0.5 + (count(DISTINCT c.siren) - 2) * 0.1, 1) AS score,
    m.buyer_id, NULL::VARCHAR AS supplier_id, list(m.uid ORDER BY m.uid) AS uids,
    to_json(struct_pack(address_match := true,
        supplier_ids := list(DISTINCT m.supplier_id ORDER BY m.supplier_id),
        company_urls := list_sort(list(DISTINCT
            'https://annuaire-entreprises.data.gouv.fr/entreprise/' || c.siren)))) AS evidence,
    '{SOURCE}' AS source_url
FROM decp_markets m JOIN supplier_cache c ON left(m.supplier_id, 9) = c.siren
WHERE regexp_full_match(c.address, '[0-9a-f]{{64}}')
    AND regexp_full_match(m.buyer_id, '[0-9]{{14}}')
GROUP BY m.buyer_id, c.address
HAVING count(DISTINCT c.siren) >= 2
"""


P5_HEADCOUNT = f"""
SELECT 'P5' AS rule_id, 0.5::DOUBLE AS score, m.buyer_id, m.supplier_id, [m.uid] AS uids,
    to_json(struct_pack(headcount_max := min(e.headcount_max), amount_eur := m.amount_eur,
        notification_date := m.notification_date,
        periods := list(DISTINCT struct_pack(valid_from := e.valid_from, valid_until := e.valid_until)),
        max_headcount := ?, min_contract_eur := ?, sources := list_sort(list(DISTINCT e.source_url)),
        note := 'Dated headcount is small relative to the award. Subcontractors can explain this.')) AS evidence,
    '{SOURCE}' AS source_url
FROM decp_markets m JOIN company_evidence e ON left(m.supplier_id, 9) = e.siren
    AND m.notification_date BETWEEN e.valid_from AND e.valid_until
WHERE e.headcount_max IS NOT NULL AND isfinite(m.amount_eur) AND m.amount_eur >= ?
    AND regexp_full_match(m.supplier_id, '[0-9]{{14}}')
GROUP BY m.uid, m.buyer_id, m.supplier_id, m.amount_eur, m.notification_date
HAVING count(DISTINCT e.headcount_max) = 1 AND max(e.headcount_max) <= ?
"""

P7_EXECUTIVE = f"""
SELECT DISTINCT 'P7' AS rule_id, 0.5::DOUBLE AS score, a.buyer_id, NULL::VARCHAR AS supplier_id,
    list_sort([a.uid, b.uid]) AS uids,
    to_json(struct_pack(executive_ref := person_ref,
        supplier_ids := list_sort([a.supplier_id, b.supplier_id]),
        company_sources := list_sort([ea.source_url, eb.source_url]),
        valid_from := greatest(ea.valid_from, eb.valid_from), valid_until := least(ea.valid_until, eb.valid_until),
        note := 'Verified public executive identity, not proof of bid rotation.')) AS evidence,
    '{SOURCE}' AS source_url
FROM decp_markets a JOIN decp_markets b ON a.buyer_id = b.buyer_id AND a.uid < b.uid
    AND left(a.supplier_id, 9) <> left(b.supplier_id, 9)
JOIN company_evidence ea ON left(a.supplier_id, 9) = ea.siren
JOIN company_evidence eb ON left(b.supplier_id, 9) = eb.siren
CROSS JOIN unnest(list_intersect(ea.executive_refs, eb.executive_refs)) p(person_ref)
WHERE a.notification_date BETWEEN greatest(ea.valid_from, eb.valid_from) AND least(ea.valid_until, eb.valid_until)
    AND b.notification_date BETWEEN greatest(ea.valid_from, eb.valid_from) AND least(ea.valid_until, eb.valid_until)
    AND regexp_full_match(a.buyer_id, '[0-9]{{14}}')
    AND regexp_full_match(a.supplier_id, '[0-9]{{14}}') AND regexp_full_match(b.supplier_id, '[0-9]{{14}}')
"""


def build_phase2(
    database: Path,
    probabilities: Path,
    max_suppliers: int = 25,
    company_evidence: Path | None = None,
    max_headcount: int = 9,
    min_contract_eur: float = 1000000,
) -> tuple[int, int]:
    """Cache selected companies and replace the Phase 2 indicator table.

    Returns:
        The number of new cache entries and the number of indicators.

    Raises:
        ValueError: A supplier limit, rule limit, or evidence record is invalid.
    """
    if max_suppliers < 0:
        raise ValueError("Supplier limit must be zero or greater")
    if not probabilities.is_file():
        raise ValueError("NAF and CPV file does not exist")
    if max_headcount < 0 or not 0 < min_contract_eur < float("inf"):
        raise ValueError("Invalid headcount rule limits")
    evidence_rows = None
    if company_evidence is not None:
        evidence_rows = [
            row.model_dump(mode="json")
            for row in TypeAdapter(list[CompanyEvidence]).validate_json(company_evidence.read_text())
        ]
    with duckdb.connect(str(database)) as connection:
        connection.execute("""CREATE TABLE IF NOT EXISTS supplier_cache (
            siren VARCHAR PRIMARY KEY, created DATE, address VARCHAR, fetched_at TIMESTAMP)""")
        connection.execute(
            "UPDATE supplier_cache SET address = NULL WHERE address IS NOT NULL "
            "AND NOT regexp_full_match(address, '[0-9a-f]{64}')"
        )
        suppliers = connection.execute(
            """SELECT left(f.supplier_id, 9) AS siren
            FROM procurement_flags f LEFT JOIN supplier_cache c ON left(f.supplier_id, 9) = c.siren
            WHERE regexp_full_match(f.supplier_id, '[0-9]{14}')
                AND (c.fetched_at IS NULL OR c.fetched_at < current_timestamp - INTERVAL 30 DAYS)
            GROUP BY 1 ORDER BY max(f.score) DESC, siren LIMIT ?""",
            [max_suppliers],
        ).fetchall()
        last_request = None
        for (siren,) in suppliers:
            if last_request is not None:
                time.sleep(max(0, 1 / 7 - (time.monotonic() - last_request)))
            last_request = time.monotonic()
            created, address = fetch_company(siren)
            connection.execute(
                """INSERT INTO supplier_cache VALUES (?, ?, ?, current_timestamp)
                ON CONFLICT (siren) DO UPDATE SET created = excluded.created,
                    address = excluded.address, fetched_at = excluded.fetched_at""",
                [siren, created, address],
            )
        connection.execute("BEGIN")
        try:  # ruff: ignore[too-many-statements-in-try-clause]
            connection.execute("""CREATE TABLE IF NOT EXISTS company_evidence (
                siren VARCHAR, valid_from DATE, valid_until DATE, source_url VARCHAR,
                headcount_max INTEGER, executive_refs VARCHAR[])""")
            if evidence_rows is not None:
                connection.execute("DELETE FROM company_evidence")
                if evidence_rows:
                    connection.executemany(
                        "INSERT INTO company_evidence VALUES (?, ?, ?, ?, ?, ?)",
                        [tuple(row.values()) for row in evidence_rows],
                    )
            connection.execute(
                """CREATE OR REPLACE TABLE naf_cpv_probabilities AS
                SELECT *, sum(nb_marches) OVER (PARTITION BY activite_nomenclature, activite_code) AS total_markets
                FROM (
                    SELECT activite_nomenclature, activite_code, cpv,
                        try_cast(score AS DOUBLE) AS score, try_cast(nb_marches AS INTEGER) AS nb_marches
                    FROM read_csv(?, all_varchar = true)
                ) values_by_code""",
                [str(probabilities)],
            )
            connection.execute("CREATE OR REPLACE TABLE phase2_flags AS " + " UNION ALL ".join((P4, P5, P6, P7)))
            connection.execute(
                "INSERT INTO phase2_flags " + P5_HEADCOUNT,
                [max_headcount, min_contract_eur, min_contract_eur, max_headcount],
            )
            connection.execute("INSERT INTO phase2_flags " + P7_EXECUTIVE)
            total = connection.execute("SELECT count(*) FROM phase2_flags").fetchall()[0][0]
            connection.execute("COMMIT")
        except Exception:
            connection.execute("ROLLBACK")
            raise
    return len(suppliers), total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build procurement indicators P4 to P7.")
    parser.add_argument("--database", type=Path, default=Path("decp.duckdb"), help="DuckDB file")
    parser.add_argument("--probabilities", type=Path, help="Local NAF and CPV CSV file")
    parser.add_argument("--max-suppliers", type=int, default=25, help="Maximum company API requests per run")
    parser.add_argument("--company-evidence", type=Path, help="Reviewed dated company evidence as a JSON array")
    parser.add_argument("--max-headcount", type=int, default=9)
    parser.add_argument("--min-contract-eur", type=float, default=1000000)
    args = parser.parse_args()
    csv = args.probabilities or download_probabilities(Path("probabilites-naf-cpv.csv"))
    cached, flags = build_phase2(
        args.database,
        csv,
        args.max_suppliers,
        args.company_evidence,
        args.max_headcount,
        args.min_contract_eur,
    )
    print(f"Cached {cached} suppliers and built {flags} Phase 2 indicators in {args.database}")
