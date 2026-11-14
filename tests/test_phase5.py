"""Check the local case report and its HTML trust boundary."""

from html.parser import HTMLParser
from pathlib import Path
from typing import override
from unittest.mock import patch

import duckdb
import pytest

from diaphanous_lex.phase5 import export_case, link


class Elements(HTMLParser):
    """Collect HTML elements for the report checks."""

    def __init__(self) -> None:
        super().__init__()
        self.tags: list[str] = []
        self.links: list[str] = []

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Record tag names and link targets."""
        self.tags.append(tag)
        self.links.extend(value for key, value in attrs if key == "href" and value is not None)


def test_export_case_escapes_evidence_and_counts_each_market_once(tmp_path: Path) -> None:
    """Shared suppliers and duplicate source rows must not inflate the buyer total."""
    database = tmp_path / "case.duckdb"
    output = tmp_path / "case.html"
    buyer = "12345678901234"
    with duckdb.connect(str(database)) as connection:
        connection.execute("""CREATE TABLE decp_markets AS SELECT * FROM (VALUES
            ('m1', '12345678901234', DATE '2025-01-01', 100.0),
            ('m2', '12345678901234', DATE '2025-02-01', 200.0)
        ) AS t(uid, buyer_id, notification_date, amount_eur)""")
        connection.execute("""CREATE TABLE decp_raw AS SELECT *,
            'dataset' AS sourceDataset, 'file' AS sourceFile, 'SIRET' AS titulaire_typeIdentifiant FROM (VALUES
            ('m1', 0, '12345678901234', '11111111100001', 100.0, DATE '2025-01-01', '12345678'),
            ('m1', 0, '12345678901234', '11111111100001', 100.0, DATE '2025-01-01', '12345678'),
            ('m2', 0, '12345678901234', '11111111100001', 200.0, DATE '2025-02-01', '12345678'),
            ('m2', 0, '12345678901234', '22222222200001', 200.0, DATE '2025-02-01', '12345678')
        ) AS t(uid, modification_id, acheteur_id, titulaire_id, montant, dateNotification, codeCPV)""")
        connection.execute("""CREATE TABLE procurement_flags AS SELECT 'P1' AS rule_id, 0.9 AS score,
            '12345678901234' AS buyer_id, ['m1', 'm2'] AS uids,
            '{"text":"<script>alert(1)</script>"}'::JSON AS evidence,
            'javascript:alert(1)' AS source_url""")
        connection.execute("""CREATE TABLE influence_flags AS SELECT 'I3' AS rule_id, 1.0 AS score,
            ['m2', 'other-buyer-market'] AS reference_ids,
            '{"siren":"111111111","register_source":"https://www.hatvp.fr/"}'::JSON AS evidence""")
    assert export_case(database, output, buyer, max_rows=1) == output
    report = output.read_text()
    parsed = Elements()
    parsed.feed(report)
    assert "300.00 EUR" in report
    assert "I3: risk indicator" in report
    assert "HATVP: same SIREN" in report
    assert "other-buyer-market" not in report
    assert "&lt;script&gt;" in report
    assert "script" not in parsed.tags
    assert all(url.startswith("https://") for url in parsed.links)
    assert "svg" in parsed.tags
    assert "table" in parsed.tags
    assert "limit reached" in report
    assert "No loaded link" in report
    assert link('https://example.org/" onclick="bad') == (
        '<a href="https://example.org/&quot; onclick=&quot;bad" rel="noreferrer">'
        "https://example.org/&quot; onclick=&quot;bad</a>"
    )
    with duckdb.connect(str(database), read_only=True) as connection:
        assert not any(row[0].startswith("report_") for row in connection.execute("SHOW TABLES").fetchall())
    with pytest.raises(ValueError, match="SIRET"):
        export_case(database, output, "bad")
    assert output.read_text() == report
    with (
        patch("diaphanous_lex.phase5.Path.replace", side_effect=OSError("write failed")),
        pytest.raises(OSError, match="write failed"),
    ):
        export_case(database, output, buyer)
    assert output.read_text() == report
    assert not list(tmp_path.glob(".case-*"))
    with duckdb.connect(str(database)) as connection:
        connection.execute("DROP TABLE influence_flags")
        connection.execute("DELETE FROM procurement_flags")
    export_case(database, output, buyer)
    assert "No loaded indicators match" in output.read_text()
    with duckdb.connect(str(database)) as connection:
        connection.execute("""CREATE TABLE boamp_flags AS SELECT 'P8' AS rule_id, 0.5 AS score,
            '12345678901234' AS buyer_id, []::VARCHAR[] AS uids,
            '{"contract_id":"missing"}'::JSON AS evidence,
            'https://www.boamp.fr/pages/avis/?q=idweb:25-123' AS source_url""")
    export_case(database, output, buyer)
    assert "P8: risk indicator" in output.read_text()
    assert "missing" in output.read_text()
    with pytest.raises(ValueError, match="No normalized markets"):
        export_case(database, output, "99999999999999")
