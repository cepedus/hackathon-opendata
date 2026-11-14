"""Check exact BOAMP references, snapshot gaps, and P8 alerts."""

import io
import json
from datetime import date
from pathlib import Path
from unittest.mock import patch

import duckdb
import pytest

from diaphanous_lex.boamp import build_boamp, fetch_notices, parse_notice
from diaphanous_lex.phase3 import record_alerts, run_phase3, write_feeds


def award(reference: str) -> dict[str, object]:
    """Create one reviewed test award.

    Returns:
        The award record.
    """
    return {
        "notice_id": "25-123",
        "buyer_id": "12345678901234",
        "contract_id": reference,
        "awarded": "2025-01-01",
        "published": "2025-01-02",
        "supplier_ids": ["98765432100001"],
        "cpv": "12345678",
        "department": "75",
    }


def database(path: Path) -> None:
    """Create a test snapshot with exact and ambiguous contract references."""
    with duckdb.connect(str(path)) as connection:
        connection.execute("""CREATE TABLE decp_raw AS SELECT * FROM (VALUES
            ('market-a', 'MATCH', '12345678901234', 0, '75'),
            ('market-a', 'MATCH', '12345678901234', 1, '75'),
            ('market-b', 'AMBIGUOUS', '12345678901234', 0, '75'),
            ('market-c', 'AMBIGUOUS', '12345678901234', 0, '75'),
            ('market-d', 'OTHER-BUYER', '99999999999999', 0, '75'),
            (NULL, 'NULL-UID', '12345678901234', 0, '75')
        ) t(uid, id, acheteur_id, modification_id, acheteur_departement_code)""")
        connection.execute("""CREATE TABLE decp_markets (
            uid VARCHAR, supplier_id VARCHAR, cpv VARCHAR)""")
        connection.execute("""CREATE TABLE procurement_flags (
            rule_id VARCHAR, score DOUBLE, buyer_id VARCHAR, supplier_id VARCHAR,
            uids VARCHAR[], evidence JSON, source_url VARCHAR)""")
        connection.execute("CREATE TABLE phase2_flags AS SELECT * FROM procurement_flags")


def test_exact_match_and_grace_period(tmp_path: Path) -> None:
    """Duplicate source versions must not become ambiguous matches."""
    path = tmp_path / "decp.duckdb"
    database(path)
    records = [award(key) for key in ("MATCH", "AMBIGUOUS", "OTHER-BUYER", "missing", "match", "NULL-UID")]
    assert build_boamp(path, records, date(2025, 3, 2), 60) == 0
    assert build_boamp(path, records, date(2025, 3, 3), 60) == 3
    with duckdb.connect(str(path), read_only=True) as connection:
        assert connection.execute("SELECT contract_id, status FROM boamp_matches ORDER BY 1").fetchall() == [
            ("AMBIGUOUS", "ambiguous"),
            ("MATCH", "matched"),
            ("NULL-UID", "matched"),
            ("OTHER-BUYER", "missing"),
            ("match", "missing"),
            ("missing", "missing"),
        ]
        assert connection.execute("SELECT matched_uids FROM boamp_matches WHERE contract_id = 'MATCH'").fetchall() == [
            (["market-a"],),
        ]
    with pytest.raises(ValueError, match="date order"):
        build_boamp(path, [{**award("bad"), "published": "2024-01-01"}], date(2025, 3, 3))
    with pytest.raises(duckdb.ConstraintException):
        build_boamp(path, [award("duplicate"), award("duplicate")], date(2025, 3, 3))
    with duckdb.connect(str(path), read_only=True) as connection:
        assert connection.execute("SELECT count(*) FROM boamp_flags").fetchall() == [(3,)]


def test_p8_alerts_and_stable_fingerprint(tmp_path: Path) -> None:
    """A changed comparison date must not repeat a gap alert."""
    path = tmp_path / "decp.duckdb"
    database(path)
    watches = ("buyer:12345678901234", "siren:987654321", "cpv:12345678", "department:75")
    assert record_alerts(path, watches) == 0
    assert build_boamp(path, [award("missing")], date(2025, 4, 1)) == 1
    assert record_alerts(path, include_boamp=False) == 0
    assert record_alerts(path) == 4
    assert build_boamp(path, [award("missing")], date(2025, 4, 2)) == 1
    assert record_alerts(path) == 0
    write_feeds(path, tmp_path / "feeds")
    assert "P8 risk indicator" in (tmp_path / "feeds/buyer-12345678901234.xml").read_text()
    with duckdb.connect(str(path)) as connection:
        connection.execute("INSERT INTO decp_raw VALUES ('late', 'missing', '12345678901234', 0, '75')")
    assert build_boamp(path, [award("missing")], date(2025, 4, 3)) == 0


def test_native_eforms_reference() -> None:
    """Use contract references, not procedure UUIDs or internal CON identifiers."""
    extension = {
        "efac:Organizations": {
            "efac:Organization": {
                "efac:Company": {
                    "cac:PartyIdentification": {"cbc:ID": {"#text": "ORG-0001"}},
                    "cac:PartyLegalEntity": {"cbc:CompanyID": {"#text": "12345678901234"}},
                }
            }
        },
        "efac:NoticeResult": {
            "efac:LotResult": {
                "cbc:TenderResultCode": {"#text": "selec-w"},
                "efac:SettledContract": {"cbc:ID": {"#text": "CON-0001"}},
            },
            "efac:SettledContract": {
                "cbc:ID": {"#text": "CON-0001"},
                "cbc:IssueDate": "2025-01-01+01:00",
                "efac:ContractReference": {"cbc:ID": "contract-42"},
            },
        },
    }
    notice = {
        "cac:ContractingParty": {"cac:Party": {"cac:PartyIdentification": {"cbc:ID": "ORG-0001"}}},
        "ext:UBLExtensions": {"ext:UBLExtension": {"ext:ExtensionContent": {"efext:EformsExtension": extension}}},
    }
    record = {
        "nature": "ATTRIBUTION",
        "idweb": "25-123",
        "dateparution": "2025-01-02",
        "contractfolderid": "not-a-contract-reference",
        "donnees": json.dumps({"EFORMS": {"ContractAwardNotice": notice}}),
    }
    assert parse_notice(record)[0].contract_id == "contract-42"
    assert parse_notice({**record, "nature": "APPEL_OFFRE"}) == []
    assert parse_notice({**record, "donnees": '{"FNSimple": {}}'}) == []
    extension["efac:NoticeResult"]["efac:LotResult"]["cbc:TenderResultCode"] = {"#text": "not-awarded"}
    assert parse_notice({**record, "donnees": json.dumps({"EFORMS": {"ContractAwardNotice": notice}})}) == []


def test_phase3_boamp_option(tmp_path: Path) -> None:
    """Phase 3 must compare local awards before it records alerts."""
    path = tmp_path / "decp.duckdb"
    database(path)
    source = tmp_path / "boamp.json"
    source.write_text(json.dumps([award("missing")]))
    assert record_alerts(path, ("buyer:12345678901234",)) == 0
    with (
        patch("diaphanous_lex.phase3.load_decp"),
        patch("diaphanous_lex.phase3.build_phase1"),
        patch("diaphanous_lex.phase3.build_phase2"),
    ):
        assert (
            run_phase3(
                path,
                tmp_path / "source.parquet",
                tmp_path / "table.csv",
                tmp_path / "feeds",
                boamp=source,
                decp_as_of=date(2025, 4, 1),
            )
            == 1
        )
    with pytest.raises(ValueError, match="snapshot date"):
        run_phase3(path, path, path, tmp_path / "feeds", boamp=source)


def test_api_pagination() -> None:
    """The fetch must respect its cap and reject invalid response pages."""
    first = {"results": [{"nature": "ATTRIBUTION"}] * 100}
    last = {"results": [{"nature": "ATTRIBUTION"}]}
    with patch(
        "diaphanous_lex.boamp.urlopen",
        side_effect=[
            io.BytesIO(json.dumps(first).encode()),
            io.BytesIO(json.dumps(last).encode()),
        ],
    ) as request:
        assert len(fetch_notices(101, date(2025, 4, 1))) == 101
        assert "offset=100" in request.call_args.args[0].full_url
    with (
        patch("diaphanous_lex.boamp.urlopen", return_value=io.BytesIO(b'{"results": [null]}')),
        pytest.raises(ValueError, match="API response"),
    ):
        fetch_notices(1, date(2025, 4, 1))
    with pytest.raises(ValueError, match="limit"):
        fetch_notices(0, date(2025, 4, 1))
