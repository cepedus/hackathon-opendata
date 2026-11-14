"""Check review defects and the remaining procurement features with test data."""

import json
from datetime import date
from pathlib import Path

import duckdb
import pytest

from diaphanous_lex.boamp import build_boamp
from diaphanous_lex.company_evidence import CompanyEvidence
from diaphanous_lex.phase1 import build_phase1
from diaphanous_lex.phase2 import build_phase2
from diaphanous_lex.phase5 import export_case


def prepare(path: Path) -> None:
    """Create test awards with complete report columns."""
    with duckdb.connect(str(path)) as connection:
        connection.execute("""CREATE TABLE decp_raw AS SELECT *,
            'SIRET' AS titulaire_typeIdentifiant, NULL::VARCHAR AS montant_anomalie,
            0 AS modification_id, '71.12B' AS titulaire_activite_code,
            '75' AS acheteur_departement_code, 'test' AS sourceDataset, 'test' AS sourceFile,
            'Marché passé sans publicité ni mise en concurrence préalable' AS procedure
            FROM (VALUES
                ('a', '12345678901234', '11111111100001', DATE '2026-05-01', 'Services', '12345678', 31000.0),
                ('b', '12345678901234', '11111111100001', DATE '2026-05-01', 'Services', '12345678', 31000.0),
                ('c', '12345678901234', '11111111100001', DATE '2026-05-01', 'Travaux', '12345678', 51000.0),
                ('d', '12345678901234', '11111111100001', DATE '2026-05-01', 'Travaux', '12345678', 51000.0),
                ('e', '12345678901234', '11111111100001', DATE '2026-05-02', 'Services', '87654321', 2000000.0),
                ('f', '12345678901234', '22222222200001', DATE '2026-05-02', 'Services', '87654321', 10000.0)
            ) t(uid, acheteur_id, titulaire_id, dateNotification, type, codeCPV, montant)""")
        connection.execute("ALTER TABLE decp_raw ADD COLUMN id VARCHAR")
        connection.execute("UPDATE decp_raw SET id = uid")
    build_phase1(path)


def test_partition_identifier_and_p9(tmp_path: Path) -> None:
    """Keep both threshold groups and reject unknown identifier types."""
    path = tmp_path / "decp.duckdb"
    prepare(path)
    with duckdb.connect(str(path)) as connection:
        assert connection.execute("SELECT count(*) FROM procurement_flags WHERE rule_id = 'P3'").fetchall() == [(2,)]
        assert connection.execute("SELECT count(*) FROM procurement_flags WHERE rule_id = 'P9'").fetchall() == [(6,)]
        connection.execute(
            "INSERT INTO decp_raw SELECT * REPLACE (NULL AS titulaire_typeIdentifiant) FROM decp_raw WHERE uid = 'a'"
        )
        connection.execute(
            "INSERT INTO decp_raw SELECT * REPLACE ('Appel d''offres ouvert' AS procedure) "
            "FROM decp_raw WHERE uid = 'b'"
        )
        connection.execute("UPDATE decp_raw SET procedure = 'Procédure adaptée' WHERE uid = 'c'")
    build_phase1(path)
    with duckdb.connect(str(path), read_only=True) as connection:
        assert connection.execute("SELECT supplier_id FROM decp_markets WHERE uid = 'a'").fetchall() == [(None,)]
        assert connection.execute(
            "SELECT uids FROM procurement_flags WHERE rule_id = 'P9' ORDER BY uids"
        ).fetchall() == [
            (["a"],),
            (["d"],),
            (["e"],),
            (["f"],),
        ]
    with duckdb.connect(str(path)) as connection:
        connection.execute("ALTER TABLE decp_raw ADD COLUMN offresRecues INTEGER DEFAULT 2")
        connection.execute("UPDATE decp_raw SET procedure = 'Appel d''offres ouvert'")
        connection.execute("UPDATE decp_raw SET offresRecues = 1 WHERE uid = 'a'")
        connection.execute("UPDATE decp_raw SET offresRecues = 0 WHERE uid = 'e'")
        connection.execute("UPDATE decp_raw SET offresRecues = -1 WHERE uid = 'f'")
    build_phase1(path)
    with duckdb.connect(str(path), read_only=True) as connection:
        assert connection.execute(
            "SELECT uids FROM procurement_flags WHERE rule_id = 'P9' ORDER BY uids"
        ).fetchall() == [
            (["a"],),
            (["e"],),
        ]


def test_histogram_and_p8_only_buyer(tmp_path: Path) -> None:
    """A buyer with no DECP market must still receive a BOAMP evidence report."""
    path = tmp_path / "decp.duckdb"
    output = tmp_path / "case.html"
    prepare(path)
    export_case(path, output, "12345678901234")
    report = output.read_text()
    assert "Amounts histogram" in report
    assert "<meter" in report
    assert "Year" in report
    assert "Threshold EUR" in report
    build_boamp(
        path,
        [
            {
                "notice_id": "25-123",
                "buyer_id": "99999999999999",
                "contract_id": "missing",
                "awarded": "2025-01-01",
                "published": "2025-01-02",
            }
        ],
        date(2026, 1, 1),
    )
    export_case(path, output, "99999999999999")
    report = output.read_text()
    assert "0 normalized markets" in report
    assert "P8: risk indicator" in report
    assert "missing" in report
    with pytest.raises(ValueError, match="No normalized"):
        export_case(path, output, "88888888888888")


def test_reviewed_influence_timeline(tmp_path: Path) -> None:
    """Report only reviewed influence links for this buyer's suppliers."""
    path = tmp_path / "decp.duckdb"
    output = tmp_path / "case.html"
    prepare(path)
    with duckdb.connect(str(path)) as connection:
        connection.execute("""CREATE TABLE influence_organizations AS SELECT 'org-1' AS id, '111111111' AS siren;
            CREATE TABLE influence_amendments AS SELECT 'amendment-test' AS uid,
                DATE '2026-01-01' AS deposited, 'TEXT1' AS text_ref, 'PA123' AS actor_ref;
            CREATE TABLE influence_flags AS SELECT * FROM (VALUES
                ('I1', 0.3, ['amendment-test'], '{"organization_id":"org-1","action_source":"https://www.hatvp.fr/"}'::JSON),
                ('I2', 0.6, ['amendment-test'], '{"siren":"111111111"}'::JSON),
                ('I2', 0.6, ['unrelated-amendment'], '{"siren":"999999999"}'::JSON)
            ) t(rule_id, score, reference_ids, evidence)""")
    export_case(path, output, "12345678901234")
    report = output.read_text()
    assert "I1: risk indicator" in report
    assert "I2: risk indicator" in report
    assert "amendment-test" in report
    assert "Reviewed influence timeline" in report
    assert "unrelated-amendment" not in report


def test_dated_headcount_and_executives(tmp_path: Path) -> None:
    """Only dated company evidence can support size and executive indicators."""
    path = tmp_path / "decp.duckdb"
    prepare(path)
    csv = tmp_path / "probabilities.csv"
    csv.write_text("activite_nomenclature,activite_code,cpv,score,nb_marches\nNAFREV2,71.12B,12345678,0.5,5\n")
    evidence = tmp_path / "companies.json"
    records = [
        {
            "siren": siren,
            "valid_from": "2026-01-01",
            "valid_until": "2026-12-31",
            "source_url": f"https://annuaire-entreprises.data.gouv.fr/entreprise/{siren}",
            "headcount_max": 9,
            "executive_refs": ["https://data.inpi.fr/test-person-1"],
        }
        for siren in ("111111111", "222222222")
    ]
    evidence.write_text(json.dumps(records))
    assert build_phase2(path, csv, 0, evidence)[1] > 0
    with duckdb.connect(str(path), read_only=True) as connection:
        assert connection.execute("SELECT uids FROM phase2_flags WHERE rule_id = 'P5'").fetchall() == [(["e"],)]
        assert connection.execute("SELECT count(*) FROM phase2_flags WHERE rule_id = 'P7'").fetchall()[0][0] > 0
    assert build_phase2(path, csv, 0)[1] > 0
    assert build_phase2(path, csv, 0, max_headcount=8)[1] > 0
    with duckdb.connect(str(path), read_only=True) as connection:
        assert connection.execute("SELECT count(*) FROM phase2_flags WHERE rule_id = 'P5'").fetchall() == [(0,)]
    records[1]["valid_from"] = "2027-01-01"
    records[1]["valid_until"] = "2027-12-31"
    evidence.write_text(json.dumps(records))
    build_phase2(path, csv, 0, evidence)
    with duckdb.connect(str(path), read_only=True) as connection:
        assert connection.execute("SELECT count(*) FROM phase2_flags WHERE rule_id = 'P7'").fetchall() == [(0,)]
    with pytest.raises(ValueError, match="company evidence"):
        CompanyEvidence.model_validate({**records[0], "source_url": "https://invalid.example.org/"})
    with pytest.raises(ValueError, match="headcount_max"):
        CompanyEvidence.model_validate({**records[0], "headcount_max": -1})
    with pytest.raises(ValueError, match="executive_refs"):
        CompanyEvidence.model_validate({**records[0], "executive_refs": ["Same name"]})
