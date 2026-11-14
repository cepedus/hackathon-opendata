"""Check company enrichment and procurement indicators P4 to P7."""

import hashlib
import io
import json
from datetime import date
from pathlib import Path
from unittest.mock import patch

import duckdb
import pytest

from diaphanous_lex.conf import AppSecrets
from diaphanous_lex.phase2 import build_phase2, download_probabilities, fetch_company


def test_company_response_uses_exact_siren() -> None:
    """A search result with a different SIREN must not join a supplier."""
    with patch.dict("os.environ", {"HEMICYCLE_API_KEY": "test-key", "FEATHERLESS_API_KEY": "other"}):
        assert AppSecrets(_env_file=None).hemicycle_api_key == "test-key"
    result = {
        "entreprises": [
            {
                "siren": "111111111",
                "date_creation": "2024-01-01",
                "siege": {"adresse": "12 Rue de Paris", "commune": "75056"},
            }
        ]
    }
    payload = json.dumps(result).encode()
    address_hash = hashlib.sha256(b"75056:12 RUE DE PARIS").hexdigest()
    with (
        patch("diaphanous_lex.phase2.urlopen", side_effect=[io.BytesIO(payload), io.BytesIO(payload)]) as open_url,
        patch("diaphanous_lex.phase2.AppSecrets") as settings,
    ):
        settings.return_value.hemicycle_api_key = "test-key"
        assert fetch_company("111111111") == (date(2024, 1, 1), address_hash)
        assert fetch_company("222222222") == (None, None)
        assert open_url.call_args_list[0].args[0].get_header("Authorization") == "Bearer test-key"
        assert open_url.call_args_list[0].args[0].get_header("Hemicycle-version") == "2026-10-01"
    with pytest.raises(ValueError, match="SIREN"):
        fetch_company("bad")


def test_download_probabilities_preserves_the_previous_file(tmp_path: Path) -> None:
    """A short or invalid resource must not replace the local CSV file."""
    target = tmp_path / "probabilites-naf-cpv.csv"
    target.write_text("old file")
    content = b"activite_nomenclature,activite_code,cpv,score,nb_marches\nNAFREV2,71.12B,12345678,0.01,5\n"
    resource = {
        "title": "probabilites-naf-cpv.csv",
        "format": "csv",
        "url": "https://static.data.gouv.fr/resources/probabilites-naf-cpv.csv",
        "filesize": len(content),
    }
    metadata = json.dumps({"resources": [resource]}).encode()
    with (
        patch("diaphanous_lex.phase2.urlopen", side_effect=[io.BytesIO(metadata), io.BytesIO(content[:-1])]),
        pytest.raises(ValueError, match="Incomplete"),
    ):
        download_probabilities(target)
    assert target.read_text() == "old file"
    with patch("diaphanous_lex.phase2.urlopen", side_effect=[io.BytesIO(metadata), io.BytesIO(content)]):
        assert download_probabilities(target) == target
    assert target.read_bytes() == content


def test_phase2_rules_and_cache(tmp_path: Path) -> None:
    """A second run must reuse the cache and preserve the four indicators."""
    database = tmp_path / "decp.duckdb"
    csv = tmp_path / "probabilities.csv"
    csv.write_text(
        "activite_nomenclature,activite_code,cpv,score,rank,nb_marches\n"
        "NAFREV2,71.12B,12345678,0.005,2,5\n"
        "NAFREV2,71.12B,87654321,0.995,1,995\n"
    )
    with duckdb.connect(str(database)) as connection:
        connection.execute("""CREATE TABLE decp_markets AS SELECT * FROM (VALUES
            ('a', '12345678901234', DATE '2024-06-01', '11111111100001', 100.0, '12345678'),
            ('b', '12345678901234', DATE '2024-06-10', '22222222200001', 100.0, '12345678')
        ) AS t(uid, buyer_id, notification_date, supplier_id, amount_eur, cpv)""")
        connection.execute("""CREATE TABLE decp_raw AS SELECT * FROM (VALUES
            ('a', 0, 100.0, NULL::VARCHAR, '71.12B'),
            ('a', 1, 160.0, NULL::VARCHAR, '71.12B'),
            ('b', 0, 100.0, NULL::VARCHAR, '71.12B')
        ) AS t(uid, modification_id, montant, montant_anomalie, titulaire_activite_code)""")
        connection.execute("""CREATE TABLE procurement_flags AS SELECT * FROM (VALUES
            ('11111111100001', 0.9), ('22222222200001', 0.9)
        ) AS t(supplier_id, score)""")
    address_hash = hashlib.sha256(b"75056:12 RUE DE PARIS").hexdigest()
    with patch("diaphanous_lex.phase2.fetch_company", return_value=(date(2024, 1, 1), address_hash)) as fetch:
        assert build_phase2(database, csv, 2) == (2, 6)
        assert build_phase2(database, csv, 2) == (0, 6)
        assert fetch.call_count == 2
    with duckdb.connect(str(database), read_only=True) as connection:
        assert connection.execute("SELECT rule_id, count(*) FROM phase2_flags GROUP BY 1 ORDER BY 1").fetchall() == [
            ("P4", 1),
            ("P5", 2),
            ("P6", 2),
            ("P7", 1),
        ]
        assert connection.execute("SELECT count(DISTINCT siren) FROM supplier_cache").fetchall()[0][0] == 2
        p7 = connection.execute("SELECT evidence FROM phase2_flags WHERE rule_id = 'P7'").fetchall()[0][0]
        assert len(json.loads(p7)["company_urls"]) == 2
        assert "12 RUE DE PARIS" not in p7
    with duckdb.connect(str(database)) as connection:
        connection.execute("UPDATE supplier_cache SET address = '12 RUE DE PARIS' WHERE siren = '111111111'")
    assert build_phase2(database, csv, 0) == (0, 5)
    with duckdb.connect(str(database), read_only=True) as connection:
        assert connection.execute("SELECT address FROM supplier_cache WHERE siren = '111111111'").fetchall() == [
            (None,)
        ]
    with pytest.raises(ValueError, match="limit"):
        build_phase2(database, csv, -1)
