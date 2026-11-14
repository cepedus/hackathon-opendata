"""Export one buyer case as a local HTML report."""

import argparse
import json
import re
import tempfile
from collections.abc import Sequence
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

import duckdb

from diaphanous_lex.phase1 import SOURCE

RULES = {
    "P1": "Supplier share of at least 50%, with three wins and five buyer markets in one calendar year.",
    "P2": "Original amount from 90% to less than 100% of the dated threshold.",
    "P3": "Same buyer, supplier, and CPV within 30 days, with a total at or above the threshold.",
    "P4": "The last amendment raises the original amount by at least 50%.",
    "P5": "Recent company creation or a large award relative to dated headcount evidence.",
    "P6": "A rare NAF and CPV pair in the reference table, not an independent sector check.",
    "P7": "Different supplier SIRENs share an address or a verified executive. Lawful business links can explain this.",
    "P8": "BOAMP award has no exact buyer and contract reference in the dated DECP snapshot after the grace period.",
    "P9": "The source states no competition or at most one offer. Legal exceptions can apply.",
    "I1": "Time overlap on a reviewed text reference, not proof of influence.",
    "I2": "A declared company interest and an exact company citation, not proof of a conflict.",
    "I3": "Exact SIREN identity between a supplier and a registered organisation, not proof of influence.",
}


def link(url: str) -> str:
    """Render an HTTPS source link or plain text for an invalid URL.

    Returns:
        Safe HTML for the source.
    """
    try:
        parsed = urlsplit(url)
        safe = parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password
    except ValueError:
        safe = False
    text = escape(url)
    return f'<a href="{text}" rel="noreferrer">{text}</a>' if safe else text


def table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    """Render a data table with escaped values and column headings.

    Returns:
        The HTML table.
    """
    head = "".join(f'<th scope="col">{escape(value)}</th>' for value in headers)
    body = "".join(
        "<tr>"
        + "".join(f"<td>{escape(str(value)) if value is not None else 'Unknown'}</td>" for value in row)
        + "</tr>"
        for row in rows
    )
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def graph(buyer: str, suppliers: Sequence[Sequence[object]]) -> str:
    """Draw market counts with a text table as the accessible alternative.

    Returns:
        The SVG graph.
    """
    height = max(150, 80 * len(suppliers) + 40)
    middle = height // 2
    parts = [
        f'<svg viewBox="0 0 940 {height}" role="img" aria-labelledby="graph-title graph-description">',
        '<title id="graph-title">Buyer and supplier graph</title>',
        '<desc id="graph-description">Lines count distinct markets. Dashed lines show exact SIREN register links. '
        "The next table gives the same values.</desc>",
        f'<rect x="5" y="{middle - 25}" width="215" height="50" rx="6"/>',
        f'<text x="112" y="{middle + 5}" text-anchor="middle">Buyer {buyer}</text>',
    ]
    for index, (supplier, count, registered) in enumerate(suppliers):
        y = 55 + index * 80
        parts.extend(
            [
                f'<path d="M220 {middle} L365 {y}"/><text x="290" y="{y - 7}">{count} markets</text>',
                f'<rect x="365" y="{y - 22}" width="210" height="44" rx="6"/>',
                f'<text x="470" y="{y + 5}" text-anchor="middle">{escape(str(supplier))}</text>',
            ]
        )
        if registered == "Exact SIREN":
            parts.append(
                f'<path class="register" d="M575 {y} L680 {y}"/><text x="690" y="{y + 5}">HATVP: same SIREN</text>'
            )
    return "".join(parts) + "</svg>"


def card(
    connection: duckdb.DuckDBPyConnection,
    rule: str,
    score: float,
    references: list[str],
    evidence: str,
    source: str,
    row_limit: int,
) -> str:
    """Render one rule, its evidence, and a bounded set of source rows.

    Returns:
        The HTML evidence card.
    """
    payload = json.loads(evidence)
    rows = connection.execute(
        """SELECT * FROM report_rows WHERE uid IN (SELECT unnest(?))
        ORDER BY uid, modification_id NULLS LAST, titulaire_id LIMIT ?""",
        [references, row_limit + 1],
    ).fetchall()
    headers = [column[0] for column in connection.description]
    sources = [source] if source else []
    if isinstance(payload, dict):
        sources.extend(
            url
            for value in payload.values()
            for url in (value if isinstance(value, list) else [value])
            if isinstance(url, str) and url.startswith("https://")
        )
    source_html = "".join(f"<li>{link(url)}</li>" for url in sorted(set(sources)))
    explanation = escape(RULES.get(rule, "Rule details in the evidence."))
    return (
        f"<article><h3>{escape(rule)}: risk indicator</h3><p>{explanation}</p>"
        f"<p>Score: {score:.3f}. Scores are rule weights, not probabilities.</p>"
        + ("<p>Confidence: high for company identity only.</p>" if rule == "I3" else "")
        + f"<details><summary>Rule evidence and market IDs</summary><pre>{escape(evidence)}</pre>"
        f"<pre>{escape(json.dumps(references, ensure_ascii=False, indent=2))}</pre></details>"
        f"<ul>{source_html}</ul><details><summary>Source rows for this buyer: first {min(len(rows), row_limit)}"
        f"{' (limit reached)' if len(rows) > row_limit else ''}</summary>"
        + (table(headers, rows[:row_limit]) if rows else "<p>No source rows exist in this database snapshot.</p>")
        + "</details></article>"
    )


def histogram(connection: duckdb.DuckDBPyConnection) -> str:
    """Render threshold-relative amounts with native meters and a data table.

    Returns:
        The accessible histogram, or a coverage message.
    """
    if "procurement_thresholds" not in {row[0] for row in connection.execute("SHOW TABLES").fetchall()}:
        return "<p>No loaded threshold table exists for the amounts histogram.</p>"
    rows = connection.execute("""WITH counts AS (
        SELECT year(m.notification_date) AS year, t.amount_eur AS threshold,
            least(floor(m.amount_eur / t.amount_eur * 10), 20)::INTEGER AS bin, count(*) AS markets
        FROM report_markets m JOIN procurement_thresholds t ON m.contract_type = t.contract_type
            AND m.notification_date >= t.valid_from
            AND (t.valid_until IS NULL OR m.notification_date < t.valid_until)
        WHERE m.amount_eur > 0 AND isfinite(m.amount_eur) GROUP BY ALL
    ) SELECT y.year, y.threshold, b.bin, coalesce(c.markets, 0)
    FROM (SELECT DISTINCT year, threshold FROM counts) y CROSS JOIN range(21) b(bin)
    LEFT JOIN counts c ON c.year = y.year AND c.threshold = y.threshold AND c.bin = b.bin
    ORDER BY 1, 2, 3""").fetchall()
    if not rows:
        return "<p>No positive finite award amounts have a loaded dated threshold.</p>"
    maximum = max(row[3] for row in rows)
    bars = "".join(
        f"<li><label>{year}, {threshold} EUR, {band * 10}% to {'above' if band == 20 else str((band + 1) * 10) + '%'}: "
        f'<meter min="0" max="{maximum}" value="{count}">{count}</meter> {count} markets</label></li>'
        for year, threshold, band, count in rows
    )
    return (
        "<h3>Amounts histogram</h3><p>Original amounts relative to the dated threshold, by calendar year. "
        "Each interval includes its lower boundary, but not its upper boundary. "
        "The last interval includes all higher amounts. "
        "A bar near 100% alone does not establish contract division.</p><ul>"
        + bars
        + "</ul>"
        + table(
            ("Year", "Threshold EUR", "Lower boundary %", "Markets"),
            [(year, threshold, band * 10, count) for year, threshold, band, count in rows],
        )
    )


def export_case(
    database: Path, output: Path, buyer: str, max_cards: int = 20, max_suppliers: int = 12, max_rows: int = 100
) -> Path:
    """Export a read-only buyer case without a web server or API request.

    Returns:
        The HTML report path.

    Raises:
        ValueError: A buyer, output path, or display limit is invalid.
    """
    if re.fullmatch(r"[0-9]{14}", buyer, flags=re.ASCII) is None:
        raise ValueError("Buyer must be a 14-digit SIRET")
    if output.suffix.lower() != ".html" or output.resolve() == database.resolve():
        raise ValueError("Output must be a separate HTML file")
    if not 1 <= max_cards <= 200 or not 1 <= max_suppliers <= 100 or not 1 <= max_rows <= 1000:
        raise ValueError("Invalid report limits")
    with duckdb.connect(str(database), read_only=True) as connection:
        tables = {row[0] for row in connection.execute("SHOW TABLES").fetchall()}
        connection.execute("CREATE TEMP TABLE report_markets AS SELECT * FROM decp_markets WHERE buyer_id = ?", [buyer])
        count, start, end, total = connection.execute("""SELECT count(*),
            min(notification_date), max(notification_date),
            sum(amount_eur) FILTER (WHERE amount_eur > 0 AND isfinite(amount_eur)) FROM report_markets""").fetchall()[0]
        flag_query = "SELECT rule_id, score, uids, evidence, source_url FROM procurement_flags WHERE buyer_id = ?"
        parameters = [buyer]
        for flag_table in ("phase2_flags", "boamp_flags"):
            if flag_table in tables:
                flag_query += (
                    f" UNION ALL SELECT rule_id, score, uids, evidence, source_url FROM {flag_table} WHERE buyer_id = ?"
                )
                parameters.append(buyer)
        connection.execute("CREATE TEMP TABLE report_flags AS " + flag_query, parameters)
        connection.execute("CREATE TEMP TABLE report_register (siren VARCHAR)")
        if "influence_flags" in tables:
            connection.execute("""INSERT INTO report_register
                SELECT DISTINCT json_extract_string(evidence, '$.siren') FROM influence_flags
                WHERE rule_id = 'I3' AND list_has_any(reference_ids, (SELECT list(uid) FROM report_markets))""")
            connection.execute("""INSERT INTO report_flags
                SELECT rule_id, score, list_sort(list_intersect(reference_ids, (SELECT list(uid) FROM report_markets))),
                    evidence, '' FROM influence_flags
                WHERE rule_id = 'I3' AND list_has_any(reference_ids, (SELECT list(uid) FROM report_markets))""")
        influence_timeline = "<p>No reviewed I1 or I2 links exist for these suppliers.</p>"
        if {"influence_organizations", "influence_amendments", "influence_flags"} <= tables:
            connection.execute("""CREATE TEMP TABLE report_company_sirens AS
                SELECT DISTINCT left(r.titulaire_id, 9) AS siren FROM decp_raw r
                JOIN report_markets m USING (uid) WHERE r.modification_id = 0
                    AND r.titulaire_typeIdentifiant = 'SIRET' AND regexp_full_match(r.titulaire_id, '[0-9]{14}')""")
            connection.execute("""CREATE TEMP TABLE report_influence AS SELECT * FROM influence_flags f
                WHERE (rule_id = 'I2' AND json_extract_string(evidence, '$.siren') IN
                    (SELECT siren FROM report_company_sirens))
                OR (rule_id = 'I1' AND json_extract_string(evidence, '$.organization_id') IN
                    (SELECT id FROM influence_organizations
                        WHERE siren IN (SELECT siren FROM report_company_sirens)))""")
            connection.execute("""INSERT INTO report_flags SELECT rule_id, score, []::VARCHAR[],
                json_merge_patch(evidence, to_json(struct_pack(amendment_ids := reference_ids))),
                'https://data.assemblee-nationale.fr/' FROM report_influence""")
            timeline = connection.execute("""SELECT deposited, uid, text_ref, actor_ref FROM influence_amendments
                WHERE uid IN (SELECT unnest(reference_ids) FROM report_influence) ORDER BY deposited, uid""").fetchall()
            if timeline:
                influence_timeline = table(("Amendment date", "Amendment ID", "Text", "Author"), timeline)
        suppliers = connection.execute(
            """SELECT r.titulaire_id AS supplier, count(DISTINCT r.uid) AS markets,
            CASE WHEN left(r.titulaire_id, 9) IN (SELECT siren FROM report_register)
                THEN 'Exact SIREN' ELSE 'No loaded link' END AS register_link
            FROM decp_raw r JOIN report_markets m USING (uid)
            WHERE r.modification_id = 0 AND r.titulaire_typeIdentifiant = 'SIRET'
                AND regexp_full_match(r.titulaire_id, '[0-9]{14}')
            GROUP BY r.titulaire_id ORDER BY markets DESC, supplier LIMIT ?""",
            [max_suppliers],
        ).fetchall()
        flags = connection.execute(
            """SELECT * FROM report_flags ORDER BY rule_id, score DESC, to_json(uids)
            LIMIT ?""",
            [max_cards],
        ).fetchall()
        flag_count = connection.execute("SELECT count(*) FROM report_flags").fetchall()[0][0]
        if count == 0 and flag_count == 0:
            raise ValueError("No normalized markets or indicators exist for this buyer")
        amounts_histogram = histogram(connection)
        connection.execute("""CREATE TEMP TABLE report_rows AS
            SELECT r.uid, r.modification_id, r.acheteur_id, r.titulaire_id, r.montant, r.dateNotification,
                r.codeCPV, r.sourceDataset, r.sourceFile
            FROM decp_raw r JOIN report_markets m USING (uid)
            WHERE r.uid IN (SELECT unnest(uids) FROM report_flags)""")
        cards = "".join(
            card(connection, rule, score, refs, evidence, source, max_rows)
            for rule, score, refs, evidence, source in flags
        )
    amount = f"{total:,.2f} EUR" if total is not None else "Unknown"
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Procurement case: {buyer}</title><style>
body{{font:1rem/1.6 system-ui,sans-serif;max-width:72rem;margin:auto;padding:1.5rem;color:#17202a;background:#fff}}
a{{color:#0645ad}} a:focus,summary:focus{{outline:3px solid #754100}} h1,h2,h3{{line-height:1.3}}
article{{border:1px solid #667;padding:1rem;margin:1rem 0}} .scroll{{overflow:auto}}
table{{border-collapse:collapse;width:100%}} th,td{{border:1px solid #aaa;padding:.4rem;text-align:left}}
pre{{white-space:pre-wrap;overflow-wrap:anywhere}} summary{{cursor:pointer}} svg{{width:100%;height:auto}}
svg rect{{fill:#eef4fa;stroke:#334}} svg path{{stroke:#334;fill:none}} svg text{{font:14px system-ui}}
.register{{stroke-dasharray:5 4}} .notice{{border-left:5px solid #754100;padding:1rem;background:#fff6df}}
</style></head><body><main><h1>Procurement case: buyer {buyer}</h1>
<p>Report date: {datetime.now(UTC).isoformat()}. This report uses the current local database snapshot.</p>
<p class="notice">Risk indicators, not findings of wrongdoing. Verify every source before publication.
A register link shows company identity, not proof of influence.</p>
<h2>1. Follow the award</h2><p>This buyer has {count} normalized markets,
dated {escape(str(start)) if start else "Unknown"} to {escape(str(end)) if end else "Unknown"}.
Known positive original amounts total {amount}.
Each market contributes its amount once, including shared-supplier markets.</p>
<p>This is an identifier-based case, not a named accusation.
Missing, conflicting, and non-positive amounts do not enter the total.</p>
{amounts_histogram}
<h2>2. Follow the supplier</h2><p>First {len(suppliers)} suppliers by distinct market count,
with a display limit of {max_suppliers}.
Shared markets count for each supplier. Lines do not assign spend to a supplier.</p>
{graph(buyer, suppliers)}{table(("Supplier SIRET", "Distinct markets", "HATVP register link"), suppliers)}
<p>No loaded link does not prove absence from the register. Phase 4 coverage can be incomplete.</p>
<h3>Reviewed influence timeline</h3>{influence_timeline}
<h2>3. Check the evidence</h2><p>This buyer has {flag_count} loaded indicators. This report shows {len(flags)} cards,
with a display limit of {max_cards}. Each card shows at most {max_rows} source rows for this buyer.</p>
{cards or "<p>No loaded indicators match this buyer.</p>"}
<h2>4. Test the alternative explanation</h2><p>Repeat awards can reflect a framework agreement or a specialist supplier.
Shared suppliers can share a legitimate contract. Publication delays and source gaps can change these results.</p>
<p>Check contract scope, procedure, dates, and amendments in the original documents.
Scores are not calibrated probabilities.</p>
<p>DECP source: {link(SOURCE)}.</p></main></body></html>"""
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output.parent, prefix=".case-", delete=False) as temporary:
        path = Path(temporary.name)
    try:
        path.write_text(page, encoding="utf-8")
        path.replace(output)
    finally:
        path.unlink(missing_ok=True)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Export a buyer case with a supplier graph and evidence cards.")
    parser.add_argument("--database", type=Path, default=Path("decp.duckdb"))
    parser.add_argument("--buyer", required=True, help="Buyer SIRET")
    parser.add_argument("--output", type=Path, default=Path("reports/case.html"))
    parser.add_argument("--max-cards", type=int, default=20)
    parser.add_argument("--max-suppliers", type=int, default=12)
    parser.add_argument("--max-rows", type=int, default=100)
    args = parser.parse_args()
    result = export_case(args.database, args.output, args.buyer, args.max_cards, args.max_suppliers, args.max_rows)
    print(f"Case report: {result}")
