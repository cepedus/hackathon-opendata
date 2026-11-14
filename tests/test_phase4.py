"""Check influence joins, evidence validation, and API pagination."""

import io
import json
from pathlib import Path
from unittest.mock import patch

import duckdb
import pytest

from diaphanous_lex.phase4 import Action, Interest, build_phase4, fetch_rows, query_dataset, rebuild_influence


def test_phase4_exact_links_and_atomic_update(tmp_path: Path) -> None:
    """Only exact references and valid evidence periods can create links."""
    database = tmp_path / "decp.duckdb"
    actions = tmp_path / "actions.json"
    interests = tmp_path / "interests.json"
    action = {
        "organization_id": "org-1",
        "text_ref": "TEXT1",
        "valid_from": "2025-01-01",
        "valid_until": "2025-12-31",
        "source_url": "https://www.hatvp.fr/action/1",
    }
    interest = {
        "actor_ref": "PA123",
        "siren": "123456789",
        "valid_from": "2025-01-01",
        "valid_until": "2025-12-31",
        "source_url": "https://www.hatvp.fr/declaration/1",
        "actor_source_url": "https://www.assemblee-nationale.fr/acteur/PA123",
    }
    actions.write_text(json.dumps([action]))
    interests.write_text(json.dumps([interest]))
    with duckdb.connect(str(database)) as connection:
        connection.execute("CREATE TABLE decp_markets AS SELECT 'market-1' AS uid")
        connection.execute("""CREATE TABLE decp_raw AS SELECT 'market-1' AS uid,
            '12345678900001' AS titulaire_id, 'SIRET' AS titulaire_typeIdentifiant, 0 AS modification_id""")
    rows = {
        "representants_interets": [
            {"id": "org-1", "identifiant_national": "123456789", "denomination": "Company"},
            {"id": "org-2", "identifiant_national": "999999999", "denomination": "Company"},
        ],
        "amendements": [
            {
                "uid": "a1",
                "ref_texte_legislatif": "TEXT1",
                "acteur_ref": "PA123",
                "date_depot": "2025-06-01",
                "dispositif": "Company SIREN: 123456789.",
            },
            {
                "uid": "a2",
                "ref_texte_legislatif": "TEXT2",
                "acteur_ref": "PA123",
                "date_depot": "2025-06-01",
                "dispositif": "Amount 123456789. SIREN: 01234567890.",
            },
            {
                "uid": "a3",
                "ref_texte_legislatif": "TEXT1",
                "acteur_ref": "PA123",
                "date_depot": "2026-06-01",
                "dispositif": "Company SIREN: 123456789.",
            },
        ],
        "scrutins": [{"uid": "v1", "date_scrutin": "2025-06-01", "titre": "Public vote"}],
        "votes": [{"scrutin_ref": "v1", "acteur_ref": "PA123", "position": "pour"}],
    }
    with patch("diaphanous_lex.phase4.fetch_rows", side_effect=list(rows.values()) * 3):
        assert build_phase4(database, actions, interests) == 3
        with duckdb.connect(str(database), read_only=True) as connection:
            assert connection.execute("SELECT rule_id, reference_ids FROM influence_flags ORDER BY 1").fetchall() == [
                ("I1", ["a1"]),
                ("I2", ["a1"]),
                ("I3", ["market-1"]),
            ]
            assert connection.execute("SELECT count(*) FROM influence_votes").fetchall()[0][0] == 1
        assert rebuild_influence(database) == 3
        assert build_phase4(database) == 3
        rows["representants_interets"].append(rows["representants_interets"][0])
        with pytest.raises(duckdb.ConstraintException):
            build_phase4(database, actions, interests)
        with duckdb.connect(str(database), read_only=True) as connection:
            assert connection.execute("SELECT count(*) FROM influence_flags").fetchall()[0][0] == 3
    with pytest.raises(ValueError, match="period"):
        Action.model_validate({**action, "valid_until": "2024-01-01"})
    with pytest.raises(ValueError, match="source"):
        Interest.model_validate({**interest, "source_url": "http://www.hatvp.fr/"})
    actions.write_text("{}")
    with patch("diaphanous_lex.phase4.fetch_rows") as fetch:
        with pytest.raises(ValueError, match="list_type"):
            build_phase4(database, actions)
        fetch.assert_not_called()
    actions.write_text("[]")
    assert rebuild_influence(database, actions=actions) == 2
    interests.write_text("{}")
    with pytest.raises(ValueError, match="JSON array"):
        rebuild_influence(database, interests=interests)
    assert rebuild_influence(database) == 2


def test_phase4_api_settings_and_pagination() -> None:
    """API calls need authentication, and pagination must advance."""
    payload = json.dumps({"lignes": [{"id": "x"}], "tronque": False, "decalage_suivant": None}).encode()
    with (
        patch("diaphanous_lex.phase4.urlopen", return_value=io.BytesIO(payload)) as open_url,
        patch("diaphanous_lex.phase4.AppSecrets") as settings,
    ):
        settings.return_value.hemicycle_api_key = "test-key"
        assert query_dataset("votes", 1, 0, "v1")["lignes"] == [{"id": "x"}]
        request = open_url.call_args.args[0]
        assert request.get_header("Authorization") == "Bearer test-key"
        assert json.loads(request.data)["filtres"] == [{"colonne": "scrutin_ref", "op": "eq", "valeur": "v1"}]
    with patch(
        "diaphanous_lex.phase4.query_dataset",
        side_effect=[
            {"lignes": [{"id": "a"}], "decalage_suivant": 1},
            {"lignes": [{"id": "b"}], "decalage_suivant": None},
        ],
    ):
        assert fetch_rows("representants_interets", 10) == [{"id": "a"}, {"id": "b"}]
    with (
        patch("diaphanous_lex.phase4.query_dataset", return_value={"lignes": [{"id": "a"}], "decalage_suivant": 0}),
        pytest.raises(ValueError, match="pagination"),
    ):
        fetch_rows("representants_interets", 10)
