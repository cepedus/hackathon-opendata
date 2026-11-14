"""Check the Phase 3 snapshot and RSS alert flow."""

import os
import subprocess
from pathlib import Path
from xml.etree.ElementTree import fromstring

import duckdb
import pytest

from diaphanous_lex.phase3 import parse_watch, record_alerts, run_phase3, write_feeds


def test_watchlist_diff_and_rss(tmp_path: Path) -> None:
    """A first run creates a baseline, and each new flag creates one alert per watch."""
    db = tmp_path / "test.duckdb"
    buyer = "12345678901234"
    supplier = "98765432100001"
    watches = (f"buyer:{buyer}", "siren:987654321", "department:75", "cpv:12345678")
    with duckdb.connect(str(db)) as con:
        con.execute("""CREATE TABLE decp_markets AS SELECT * FROM (VALUES
            ('old', '12345678901234', '98765432100001', '12345678'),
            ('new', '12345678901234', '98765432100001', '12345678')
        ) AS t(uid, buyer_id, supplier_id, cpv)""")
        con.execute("""CREATE TABLE decp_raw AS SELECT * FROM (VALUES
            ('old', 0, '75'), ('new', 0, '75')
        ) AS t(uid, modification_id, acheteur_departement_code)""")
        con.execute("""CREATE TABLE procurement_flags AS SELECT 'P2'::VARCHAR AS rule_id,
            0.95::DOUBLE AS score, '12345678901234'::VARCHAR AS buyer_id,
            '98765432100001'::VARCHAR AS supplier_id, ['old']::VARCHAR[] AS uids,
            to_json(struct_pack(amount := 38000)) AS evidence,
            'https://www.data.gouv.fr/'::VARCHAR AS source_url""")
        con.execute("CREATE TABLE phase2_flags AS SELECT * FROM procurement_flags WHERE false")
    with pytest.raises(ValueError, match="watchlist"):
        parse_watch("buyer:../../secret")
    assert record_alerts(db, watches) == 0
    with duckdb.connect(str(db)) as con:
        con.execute(
            """INSERT INTO procurement_flags SELECT 'P2', 0.96, ?, ?, ['new'],
            to_json(struct_pack(text := '<check>')), 'https://www.data.gouv.fr/'""",
            [buyer, supplier],
        )
    assert record_alerts(db) == 4
    assert record_alerts(db) == 0
    with duckdb.connect(str(db), read_only=True) as con:
        assert con.execute("SELECT count(*) FROM alerts").fetchall()[0][0] == 4
        assert con.execute("SELECT count(*) FROM seen_flags").fetchall()[0][0] == 2
    write_feeds(db, tmp_path / "feeds")
    root = fromstring((tmp_path / "feeds" / f"buyer-{buyer}.xml").read_bytes())
    assert root.findtext("channel/item/guid")
    assert "<check>" in root.findtext("channel/item/description", "")
    assert len(list((tmp_path / "feeds").glob("*.xml"))) == 4


def test_nightly_installer_keeps_existing_jobs(tmp_path: Path) -> None:
    """Two installs must add only one job and keep the old jobs."""
    crontab = tmp_path / "crontab"
    crontab.write_text('#!/bin/sh\nif [ "$1" = \'-l\' ]; then cat "$FAKE_CRONTAB"; else cat > "$FAKE_CRONTAB"; fi\n')
    crontab.chmod(0o755)
    current = tmp_path / "current"
    current.write_text("15 2 * * * echo keep\n")
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "FAKE_CRONTAB": str(current)}
    script = Path(__file__).resolve().parents[1] / "scripts/install-nightly.sh"
    for _ in range(2):
        subprocess.run(["sh", str(script)], env=env, check=True, capture_output=True, text=True)
    assert current.read_text().startswith("15 2 * * * echo keep\n")
    assert current.read_text().count("# diaphanous-lex phase3") == 1


def test_nightly_command_with_local_decp(tmp_path: Path) -> None:
    """A new market in a Parquet refresh creates one buyer alert."""
    db = tmp_path / "decp.duckdb"
    parquet = tmp_path / "decp.parquet"
    csv = tmp_path / "probabilities.csv"
    csv.write_text("activite_nomenclature,activite_code,cpv,score,nb_marches\nNAFREV2,71.12B,12345678,0.5,1\n")
    with duckdb.connect() as con:
        con.execute(
            """COPY (
            SELECT 'old' AS uid, '12345678901234' AS acheteur_id, '98765432100001' AS titulaire_id,
                'SIRET' AS titulaire_typeIdentifiant, 38000.0 AS montant,
                NULL::VARCHAR AS montant_anomalie, DATE '2025-01-01' AS dateNotification,
                'Services' AS type, '12345678' AS codeCPV, 0 AS modification_id,
                '71.12B' AS titulaire_activite_code, '75' AS acheteur_departement_code
        ) TO ? (FORMAT PARQUET)""",
            [str(parquet)],
        )
    feeds = tmp_path / "feeds"
    watch = ("buyer:12345678901234",)
    assert run_phase3(db, parquet, csv, feeds, watch, 0) == 0
    with duckdb.connect() as con:
        con.execute(
            """COPY (
            SELECT * FROM read_parquet(?) UNION ALL
            SELECT 'new', '12345678901234', '98765432100001', 'SIRET', 39000.0,
                NULL::VARCHAR, DATE '2025-02-01', 'Services', '87654321', 0, '71.12B', '75'
        ) TO ? (FORMAT PARQUET)""",
            [str(parquet), str(tmp_path / "next.parquet")],
        )
    assert run_phase3(db, tmp_path / "next.parquet", csv, feeds, (), 0) == 1
    assert run_phase3(db, tmp_path / "next.parquet", csv, feeds, (), 0) == 0
    assert fromstring((feeds / "buyer-12345678901234.xml").read_bytes()).findtext("channel/item/title")
