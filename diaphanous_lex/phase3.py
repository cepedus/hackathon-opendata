"""Refresh procurement flags and publish new watchlist matches as RSS feeds."""

import argparse
import json
import re
import tempfile
from datetime import UTC, date, timedelta
from email.utils import format_datetime
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, tostring

import duckdb

from diaphanous_lex.boamp import build_boamp, fetch_notices
from diaphanous_lex.decp import download_decp, load_decp
from diaphanous_lex.phase1 import build_phase1
from diaphanous_lex.phase2 import build_phase2, download_probabilities

PATTERNS = {
    "buyer": r"[0-9]{14}",
    "siren": r"[0-9]{9}",
    "department": r"(?:[0-9]{2,3}|2[AB])",
    "cpv": r"[0-9]{8}",
}


def parse_watch(text: str) -> tuple[str, str]:
    """Validate a watchlist selector.

    Returns:
        The watchlist kind and value.

    Raises:
        ValueError: The selector is not valid.
    """
    kind, _, value = text.partition(":")
    if kind not in PATTERNS or re.fullmatch(PATTERNS[kind], value, flags=re.ASCII) is None:
        raise ValueError(f"Invalid watchlist: {text}")
    return kind, value


SETUP = """
CREATE TABLE IF NOT EXISTS watchlists (kind VARCHAR, value VARCHAR, PRIMARY KEY (kind, value));
CREATE TABLE IF NOT EXISTS seen_flags (fingerprint VARCHAR PRIMARY KEY);
CREATE TABLE IF NOT EXISTS alert_state (id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS alerts (
    kind VARCHAR, value VARCHAR, fingerprint VARCHAR, rule_id VARCHAR, score DOUBLE,
    uids VARCHAR[], evidence JSON, source_url VARCHAR, created_at TIMESTAMP DEFAULT current_timestamp,
    PRIMARY KEY (kind, value, fingerprint)
);
"""

CURRENT = """
CREATE OR REPLACE TEMP TABLE current_flags AS
SELECT *, sha256(to_json(struct_pack(rule_id := rule_id, buyer_id := buyer_id,
    supplier_id := supplier_id, uids := uids, evidence := CASE WHEN rule_id = 'P8'
        THEN json_merge_patch(evidence, '{"decp_as_of":null}') ELSE evidence END))::VARCHAR) AS fingerprint
FROM (
    SELECT rule_id, score, buyer_id, supplier_id, list_sort(uids) AS uids, evidence, source_url
    FROM procurement_flags
    UNION ALL
    SELECT rule_id, score, buyer_id, supplier_id, list_sort(uids) AS uids, evidence, source_url
    FROM phase2_flags
    BOAMP_UNION
) flags;
"""

MATCHES = """
INSERT INTO alerts (kind, value, fingerprint, rule_id, score, uids, evidence, source_url)
SELECT DISTINCT w.kind, w.value, f.fingerprint, f.rule_id, f.score, f.uids, f.evidence, f.source_url
FROM watchlists w JOIN current_flags f ON
    (w.kind = 'buyer' AND f.buyer_id = w.value)
    OR (w.kind = 'siren' AND EXISTS (
        SELECT 1 FROM unnest(f.uids) x(uid) JOIN decp_markets m USING (uid)
        WHERE left(m.supplier_id, 9) = w.value))
    OR (w.kind = 'cpv' AND EXISTS (
        SELECT 1 FROM unnest(f.uids) x(uid) JOIN decp_markets m USING (uid)
        WHERE m.cpv = w.value))
    OR (w.kind = 'department' AND EXISTS (
        SELECT 1 FROM unnest(f.uids) x(uid) JOIN market_departments d USING (uid)
        WHERE d.department = w.value))
    OR (f.rule_id = 'P8' AND w.kind = 'siren' AND list_contains(
        list_transform(json_extract_string(f.evidence, '$.supplier_ids[*]'), lambda x: left(x, 9)), w.value))
    OR (f.rule_id = 'P8' AND w.kind = 'cpv' AND json_extract_string(f.evidence, '$.cpv') = w.value)
    OR (f.rule_id = 'P8' AND w.kind = 'department' AND json_extract_string(f.evidence, '$.department') = w.value)
WHERE NOT EXISTS (SELECT 1 FROM seen_flags s WHERE s.fingerprint = f.fingerprint)
ON CONFLICT DO NOTHING;
"""


def record_alerts(database: Path, watches: tuple[str, ...] = (), include_boamp: bool = True) -> int:
    """Store new alerts after the first run, with no duplicate alerts.

    Returns:
        The number of new watchlist alerts.
    """
    selectors = [parse_watch(value) for value in watches]
    with duckdb.connect(str(database)) as connection:
        connection.execute(SETUP)
        if selectors:
            connection.executemany("INSERT INTO watchlists VALUES (?, ?) ON CONFLICT DO NOTHING", selectors)
        tables = {row[0] for row in connection.execute("SHOW TABLES").fetchall()}
        boamp_union = "UNION ALL SELECT * FROM boamp_flags" if include_boamp and "boamp_flags" in tables else ""
        connection.execute(CURRENT.replace("BOAMP_UNION", boamp_union))
        connection.execute("""CREATE OR REPLACE TEMP TABLE market_departments AS
            SELECT uid, min(acheteur_departement_code) AS department FROM decp_raw
            WHERE modification_id = 0 GROUP BY uid
            HAVING count(DISTINCT acheteur_departement_code) = 1
                AND count(acheteur_departement_code) = count(*)""")
        connection.execute("BEGIN")
        try:
            before, initialized = connection.execute(
                "SELECT (SELECT count(*) FROM alerts), (SELECT count(*) FROM alert_state)"
            ).fetchall()[0]
            if initialized:
                connection.execute(MATCHES)
            count = connection.execute("SELECT count(*) FROM alerts").fetchall()[0][0] - before
            connection.execute("""INSERT INTO seen_flags SELECT DISTINCT fingerprint FROM current_flags
                ON CONFLICT DO NOTHING;
                INSERT INTO alert_state VALUES (1) ON CONFLICT DO NOTHING;
                COMMIT""")
        except Exception:
            connection.execute("ROLLBACK")
            raise
    return count


def write_feeds(database: Path, directory: Path) -> None:
    """Replace each watchlist RSS file from the stored alerts."""
    directory.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(database), read_only=True) as connection:
        watches = connection.execute("SELECT kind, value FROM watchlists ORDER BY kind, value").fetchall()
        for kind, value in watches:
            channel = Element("channel")
            SubElement(channel, "title").text = f"Procurement indicators for {kind}:{value}"
            SubElement(channel, "description").text = "Indicators, not findings of wrongdoing."
            SubElement(channel, "link").text = "https://www.data.gouv.fr/"
            rows = connection.execute(
                """SELECT fingerprint, rule_id, score, uids, evidence, source_url, created_at
                FROM alerts WHERE kind = ? AND value = ? ORDER BY created_at DESC, fingerprint LIMIT 100""",
                [kind, value],
            ).fetchall()
            for fingerprint, rule, score, uids, evidence, source, created in rows:
                item = SubElement(channel, "item")
                SubElement(item, "title").text = f"{rule} risk indicator ({score:.3f})"
                SubElement(item, "guid", isPermaLink="false").text = fingerprint
                SubElement(item, "link").text = source
                SubElement(item, "description").text = f"Markets: {', '.join(uids)}. Evidence: {evidence}"
                SubElement(item, "pubDate").text = format_datetime(created.replace(tzinfo=UTC), usegmt=True)
            rss = Element("rss", version="2.0")
            rss.append(channel)
            with tempfile.NamedTemporaryFile(dir=directory, prefix=".rss-", delete=False) as output:
                temporary = Path(output.name)
            try:
                temporary.write_bytes(tostring(rss, encoding="utf-8", xml_declaration=True))
                temporary.replace(directory / f"{kind}-{value}.xml")
            finally:
                temporary.unlink(missing_ok=True)


def run_phase3(
    database: Path,
    parquet: Path,
    probabilities: Path,
    feeds: Path,
    watches: tuple[str, ...] = (),
    max_suppliers: int = 25,
    boamp: Path | None = None,
    decp_as_of: date | None = None,
    boamp_limit: int = 0,
    grace_days: int = 60,
    company_evidence: Path | None = None,
    max_headcount: int = 9,
    min_contract_eur: float = 1000000,
) -> int:
    """Refresh source data, build indicators, and publish watchlist feeds.

    Returns:
        The number of new alerts.

    Raises:
        ValueError: The supplier limit or a watchlist is invalid.
    """
    for watch in watches:
        parse_watch(watch)
    if max_suppliers < 0:
        raise ValueError("Supplier limit must be zero or greater")
    if (
        grace_days < 0
        or not 0 <= boamp_limit <= 10000
        or (decp_as_of is not None and decp_as_of > date.today())
        or ((boamp is not None or boamp_limit) and decp_as_of is None)
    ):
        raise ValueError("BOAMP needs a snapshot date and valid limits")
    records = None
    if decp_as_of is not None and (boamp is not None or boamp_limit):
        records = (
            json.loads(boamp.read_text())
            if boamp
            else fetch_notices(boamp_limit, decp_as_of - timedelta(days=grace_days))
        )
    load_decp(parquet, database)
    build_phase1(database)
    build_phase2(database, probabilities, max_suppliers, company_evidence, max_headcount, min_contract_eur)
    if records is not None and decp_as_of is not None:
        build_boamp(database, records, decp_as_of, grace_days)
    count = record_alerts(database, watches, include_boamp=records is not None)
    write_feeds(database, feeds)
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Refresh procurement indicators and RSS feeds.")
    parser.add_argument("--database", type=Path, default=Path("decp.duckdb"))
    parser.add_argument("--decp", type=Path, help="Local DECP Parquet file; omit to download")
    parser.add_argument("--probabilities", type=Path, help="Local NAF and CPV CSV file; omit to download")
    parser.add_argument("--feeds", type=Path, default=Path("feeds"))
    parser.add_argument(
        "--watch", action="append", default=[], help="buyer:SIRET, siren:SIREN, department:code, cpv:code"
    )
    parser.add_argument("--max-suppliers", type=int, default=25)
    parser.add_argument("--boamp", type=Path, help="Local BOAMP API records or reviewed awards as a JSON array")
    parser.add_argument("--boamp-limit", type=int, default=0, help="BOAMP fetch limit. Zero disables fetch.")
    parser.add_argument("--decp-as-of", type=date.fromisoformat, help="Coverage date of the DECP snapshot")
    parser.add_argument("--grace-days", type=int, default=60)
    parser.add_argument("--company-evidence", type=Path)
    parser.add_argument("--max-headcount", type=int, default=9)
    parser.add_argument("--min-contract-eur", type=float, default=1000000)
    args = parser.parse_args()
    for watch in args.watch:
        parse_watch(watch)
    if args.max_suppliers < 0:
        parser.error("Supplier limit must be zero or greater")
    if (args.boamp is not None or args.boamp_limit) and args.decp_as_of is None:
        parser.error("BOAMP needs --decp-as-of")
    if (
        args.grace_days < 0
        or not 0 <= args.boamp_limit <= 10000
        or (args.decp_as_of is not None and args.decp_as_of > date.today())
    ):
        parser.error("Invalid BOAMP limits")
    parquet = args.decp or download_decp(Path("decp.parquet"))
    probabilities = args.probabilities or download_probabilities(Path("probabilites-naf-cpv.csv"))
    count = run_phase3(
        args.database,
        parquet,
        probabilities,
        args.feeds,
        tuple(args.watch),
        args.max_suppliers,
        args.boamp,
        args.decp_as_of,
        args.boamp_limit,
        args.grace_days,
        args.company_evidence,
        args.max_headcount,
        args.min_contract_eur,
    )
    print(f"Published {count} new watchlist alerts in {args.feeds}")
