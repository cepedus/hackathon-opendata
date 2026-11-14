"""Compare BOAMP award references with the loaded DECP snapshot."""

import argparse
import json
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Annotated, Any, Self
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import duckdb
from pydantic import BaseModel, ConfigDict, Field, model_validator

ENDPOINT = "https://www.boamp.fr/api/explore/v2.1/catalog/datasets/boamp/records"
Siret = Annotated[str, Field(pattern=r"^[0-9]{14}$")]


class Award(BaseModel):
    """One contract reference from a BOAMP award notice."""

    model_config = ConfigDict(extra="forbid")
    notice_id: str = Field(pattern=r"^[0-9]{2}-[0-9]+$")
    buyer_id: Siret
    contract_id: str = Field(min_length=1, max_length=256)
    awarded: date
    published: date
    supplier_ids: list[Siret] = Field(default_factory=list)
    cpv: str | None = Field(default=None, pattern=r"^[0-9]{8}$")
    department: str | None = Field(default=None, pattern=r"^(?:[0-9]{2,3}|2[AB])$")

    @model_validator(mode="after")
    def check_reference(self) -> Self:
        """Reject an invalid contract reference or date order.

        Returns:
            The validated award.

        Raises:
            ValueError: The reference or date order is invalid.
        """
        if self.contract_id != self.contract_id.strip() or self.awarded > self.published:
            raise ValueError("Invalid award reference or date order")
        self.supplier_ids = sorted(set(self.supplier_ids))
        return self


def objects(value: Any) -> list[dict[str, Any]]:
    """Accept the object and array forms of an XML element.

    Returns:
        The element objects.

    Raises:
        ValueError: An element has an invalid type.
    """
    if value is None:
        return []
    rows = value if isinstance(value, list) else [value]
    if any(not isinstance(row, dict) for row in rows):
        raise ValueError("Invalid BOAMP element")
    return rows


def text(node: dict[str, Any], *keys: str) -> str | None:
    """Read a string from a BOAMP element path.

    Returns:
        The string, or no value for an absent path.
    """
    value: Any = node
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    if isinstance(value, dict):
        value = value.get("#text")
    return value if isinstance(value, str) else None


def parse_notice(record: dict[str, Any]) -> list[Award]:
    """Read exact contract references from an eForms award notice.

    Returns:
        Supported awards, or an empty list for an unsupported notice.

    Raises:
        ValueError: A contract date has an invalid format.
    """
    if record.get("nature") != "ATTRIBUTION":
        return []
    # ponytail: Only single-buyer eForms qualify. Add legacy formats after source field verification.
    data = json.loads(record["donnees"])
    notice = data.get("EFORMS", {}).get("ContractAwardNotice")
    if not isinstance(notice, dict):
        return []
    extensions = notice.get("ext:UBLExtensions", {}).get("ext:UBLExtension", {})
    extension = extensions.get("ext:ExtensionContent", {}).get("efext:EformsExtension", {})
    buyers = {
        text(party, "cac:Party", "cac:PartyIdentification", "cbc:ID")
        for party in objects(notice.get("cac:ContractingParty"))
    }
    if None in buyers or len(buyers) != 1:
        return []
    companies = [
        org.get("efac:Company", {}) for org in objects(extension.get("efac:Organizations", {}).get("efac:Organization"))
    ]
    identifiers = {
        text(company, "cac:PartyLegalEntity", "cbc:CompanyID")
        for company in companies
        if text(company, "cac:PartyIdentification", "cbc:ID") in buyers
    }
    if len(identifiers) != 1:
        return []
    buyer = identifiers.pop()
    if buyer is None or re.fullmatch(r"[0-9]{14}", buyer) is None:
        return []
    result = extension.get("efac:NoticeResult", {})
    winners = {
        text(lot, "efac:SettledContract", "cbc:ID")
        for lot in objects(result.get("efac:LotResult"))
        if text(lot, "cbc:TenderResultCode") == "selec-w"
    }
    winners.discard(None)
    awards = []
    for contract in objects(result.get("efac:SettledContract")):
        if text(contract, "cbc:ID") not in winners:
            continue
        reference = text(contract, "efac:ContractReference", "cbc:ID")
        issued = text(contract, "cbc:IssueDate")
        if not reference or not issued:
            continue
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?:Z|[+-][0-9]{2}:[0-9]{2})?", issued) is None:
            raise ValueError("Invalid BOAMP contract date")
        awards.append(
            Award.model_validate(
                {
                    "notice_id": record["idweb"],
                    "buyer_id": buyer,
                    "contract_id": reference,
                    "awarded": issued[:10],
                    "published": record["dateparution"],
                }
            )
        )
    return awards


def fetch_notices(limit: int, as_of: date) -> list[dict[str, Any]]:
    """Fetch a bounded BOAMP award sample through the official API.

    Returns:
        The source notice records.

    Raises:
        ValueError: The limit or API response is invalid.
    """
    if not 1 <= limit <= 10000:
        raise ValueError("BOAMP limit must be from 1 to 10000")
    rows: list[dict[str, Any]] = []
    while len(rows) < limit:
        size = min(100, limit - len(rows))
        query = urlencode(
            {
                "where": f"nature=\"ATTRIBUTION\" AND dateparution <= date'{as_of.isoformat()}'",
                "order_by": "dateparution DESC, idweb ASC",
                "limit": size,
                "offset": len(rows),
            }
        )
        with urlopen(Request(f"{ENDPOINT}?{query}", headers={"User-Agent": "diaphanous-lex"}), timeout=30) as response:
            page = json.load(response)
        results = page.get("results") if isinstance(page, dict) else None
        if not isinstance(results, list) or len(results) > size or any(not isinstance(row, dict) for row in results):
            raise ValueError("Invalid BOAMP API response")
        rows.extend(results)
        if len(results) < size:
            break
    return rows


def build_boamp(database: Path, records: list[dict[str, Any]], as_of: date, grace_days: int = 60) -> int:
    """Replace BOAMP comparisons and P8 indicators in one transaction.

    Returns:
        The number of P8 indicators.

    Raises:
        ValueError: The input or comparison settings are invalid.
    """
    if grace_days < 0 or as_of > date.today() or not isinstance(records, list):
        raise ValueError("Invalid BOAMP comparison settings")
    awards = []
    supported = 0
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("Invalid BOAMP record")
        parsed = [Award.model_validate(record)] if "notice_id" in record else parse_notice(record)
        supported += bool(parsed)
        awards.extend(parsed)
    with duckdb.connect(str(database)) as connection:
        connection.execute("BEGIN")
        try:  # ruff: ignore[too-many-statements-in-try-clause]
            connection.execute("""CREATE OR REPLACE TABLE boamp_awards (
                notice_id VARCHAR, buyer_id VARCHAR, contract_id VARCHAR, awarded DATE, published DATE,
                supplier_ids VARCHAR[], cpv VARCHAR, department VARCHAR,
                PRIMARY KEY (notice_id, buyer_id, contract_id))""")
            if awards:
                connection.executemany(
                    "INSERT INTO boamp_awards VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [tuple(award.model_dump().values()) for award in awards],
                )
            connection.execute(
                """CREATE OR REPLACE TABLE boamp_coverage AS
                SELECT ?::DATE AS decp_as_of, ?::INTEGER AS grace_days, ?::INTEGER AS notice_count,
                    ?::INTEGER AS supported_count, current_timestamp AS compared_at""",
                [as_of, grace_days, len(records), supported],
            )
            connection.execute("""CREATE OR REPLACE TABLE boamp_matches AS
                SELECT a.*, CASE WHEN len(matched_uids) > 1 THEN 'ambiguous'
                        WHEN reference_rows > 0 THEN 'matched'
                        WHEN a.awarded < DATE '2022-01-01' THEN 'outside_coverage'
                        WHEN greatest(a.awarded, a.published) > c.decp_as_of - c.grace_days THEN 'pending'
                        ELSE 'missing' END AS status
                FROM (
                    SELECT a.*, count(r.id) AS reference_rows, coalesce(list_sort(list(DISTINCT r.uid)
                        FILTER (WHERE r.uid IS NOT NULL)), []::VARCHAR[]) AS matched_uids
                    FROM boamp_awards a LEFT JOIN decp_raw r
                        ON r.acheteur_id = a.buyer_id AND r.id = a.contract_id
                    GROUP BY ALL
                ) a CROSS JOIN boamp_coverage c;
                CREATE OR REPLACE TABLE boamp_flags AS
                SELECT 'P8' AS rule_id, 0.5::DOUBLE AS score, buyer_id,
                    CASE WHEN len(supplier_ids) = 1 THEN supplier_ids[1] END AS supplier_id,
                    []::VARCHAR[] AS uids,
                    to_json(struct_pack(notice_id := notice_id, contract_id := contract_id,
                        awarded := awarded, published := published, supplier_ids := supplier_ids,
                        cpv := cpv, department := department, decp_as_of := c.decp_as_of,
                        grace_days := c.grace_days,
                        note := 'No exact buyer and contract reference in the loaded DECP snapshot.'))
                        AS evidence,
                    'https://www.boamp.fr/pages/avis/?q=idweb:' || notice_id AS source_url
                FROM boamp_matches CROSS JOIN boamp_coverage c WHERE status = 'missing'""")
            count = connection.execute("SELECT count(*) FROM boamp_flags").fetchall()[0][0]
            connection.execute("COMMIT")
        except Exception:
            connection.execute("ROLLBACK")
            raise
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Compare BOAMP awards with a dated DECP snapshot.")
    parser.add_argument("--database", type=Path, default=Path("decp.duckdb"))
    parser.add_argument("--boamp", type=Path, help="Local JSON array of API records or reviewed awards")
    parser.add_argument("--decp-as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--boamp-limit", type=int, default=200)
    parser.add_argument("--grace-days", type=int, default=60)
    args = parser.parse_args()
    if args.grace_days < 0 or args.decp_as_of > date.today():
        parser.error("Invalid snapshot date or grace period")
    records = (
        json.loads(args.boamp.read_text())
        if args.boamp
        else fetch_notices(args.boamp_limit, args.decp_as_of - timedelta(days=args.grace_days))
    )
    count = build_boamp(args.database, records, args.decp_as_of, args.grace_days)
    print(f"Built {count} P8 snapshot gap indicators.")
