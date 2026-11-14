"""Check market normalization and procurement indicators."""

import json
from pathlib import Path

import duckdb

from diaphanous_lex.phase1 import build_phase1


def test_phase1_keeps_one_market_and_uses_award_amounts(tmp_path: Path) -> None:
    """Amendments and shared suppliers must not create extra market rows."""
    database = tmp_path / "test.duckdb"
    buyer = "12345678901234"
    p1_buyer = "44444444444444"
    supplier_a = "11111111111111"
    supplier_b = "22222222222222"
    other = "33333333333333"
    rows = [
        (
            f"win-{i}",
            p1_buyer,
            supplier_a if i < 3 else supplier_b,
            "SIRET",
            5000.0,
            None,
            f"2025-05-{i + 1:02d}",
            "Services",
            f"1234567{i}",
            0,
        )
        for i in range(5)
    ]
    rows += [
        ("march", buyer, other, "SIRET", 39000.0, None, "2026-03-31", "Services", "12345000", 0),
        ("april", buyer, other, "SIRET", 59000.0, None, "2026-04-01", "Services", "12345001", 0),
        ("april", buyer, other, "SIRET", 150000.0, None, "2026-04-01", "Services", "12345001", 1),
        ("works", buyer, other, "SIRET", 99000.0, None, "2026-01-01", "Travaux", "12345002", 0),
        ("old-works", buyer, other, "SIRET", 99000.0, None, "2025-12-31", "Travaux", "12345003", 0),
        ("split-a", buyer, other, "SIRET", 31000.0, None, "2026-04-02", "Services", "12345004", 0),
        ("split-b", buyer, other, "SIRET", 31000.0, None, "2026-04-15", "Services", "12345004", 0),
        ("shared", buyer, supplier_a, "SIRET", 39000.0, None, "2025-06-01", "Services", "12345005", 0),
        ("shared", buyer, supplier_b, "SIRET", 39000.0, None, "2025-06-01", "Services", "12345005", 0),
        ("no-base", buyer, supplier_a, "SIRET", 39000.0, None, "2025-06-01", "Services", "12345006", 1),
        ("bad", buyer, other, "SIRET", 39000.0, "suspect", "2025-06-01", "Services", "12345007", 0),
        ("conflict", buyer, other, "SIRET", 39000.0, None, "2025-07-01", "Services", "12345008", 0),
        ("conflict", buyer, other, "SIRET", 38000.0, None, "2025-07-01", "Services", "12345008", 0),
        ("missing-date", buyer, other, "SIRET", 39000.0, None, "2025-07-02", "Services", "12345009", 0),
        ("missing-date", buyer, other, "SIRET", 39000.0, None, None, "Services", "12345009", 0),
    ]
    with duckdb.connect(str(database)) as connection:
        connection.execute("""CREATE TABLE decp_raw (
            uid VARCHAR, acheteur_id VARCHAR, titulaire_id VARCHAR, titulaire_typeIdentifiant VARCHAR,
            montant DOUBLE, montant_anomalie VARCHAR, dateNotification DATE, type VARCHAR,
            codeCPV VARCHAR, modification_id INTEGER)""")
        connection.executemany("INSERT INTO decp_raw VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)

    assert build_phase1(database)[0] == 16
    assert build_phase1(database)[0] == 16
    with duckdb.connect(str(database), read_only=True) as connection:
        markets = connection.execute("""SELECT uid, amount_eur, supplier_id, base_rows, notification_date
            FROM decp_markets WHERE uid IN ('april', 'conflict', 'missing-date', 'no-base', 'shared')
            ORDER BY uid""").fetchall()
        flags = connection.execute(
            "SELECT rule_id, uids, evidence FROM procurement_flags ORDER BY rule_id, uids"
        ).fetchall()
        assert [(uid, amount, supplier, count) for uid, amount, supplier, count, _ in markets] == [
            ("april", 59000.0, other, 1),
            ("conflict", None, other, 2),
            ("missing-date", 39000.0, other, 2),
            ("no-base", None, None, 0),
            ("shared", 39000.0, None, 2),
        ]
        assert markets[2][4] is None
        assert [(rule, uids) for rule, uids, _ in flags] == [
            ("P1", ["april", "march", "split-a", "split-b", "works"]),
            ("P1", ["win-0", "win-1", "win-2"]),
            ("P2", ["april"]),
            ("P2", ["march"]),
            ("P2", ["shared"]),
            ("P2", ["works"]),
            ("P3", ["split-a", "split-b"]),
        ]
        assert int(json.loads(flags[-1][2])["total_eur"]) == 62000
