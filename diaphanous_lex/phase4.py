"""Load public influence evidence and build I1 to I3 indicators."""

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Self
from urllib.request import Request, urlopen

import duckdb
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter, model_validator

from diaphanous_lex.conf import AppSecrets

ENDPOINT = "https://api.hemicycle.ai/v1/jeux/interroger"
HATVP = "https://www.hatvp.fr/open-data-repertoire/"
ASSEMBLY = "https://data.assemblee-nationale.fr/"
Siren = Annotated[str, Field(pattern=r"^[0-9]{9}$")]


class Action(BaseModel):
    """A verified HATVP action with an exact Assembly text reference."""

    model_config = ConfigDict(extra="forbid")
    organization_id: str = Field(min_length=1)
    text_ref: str = Field(pattern=r"^[A-Z0-9]+$")
    valid_from: date
    valid_until: date
    source_url: HttpUrl

    @model_validator(mode="after")
    def check_evidence(self) -> Self:
        """Reject an invalid evidence period or an insecure source.

        Returns:
            The validated action.

        Raises:
            ValueError: The period or source is invalid.
        """
        if (
            self.valid_until < self.valid_from
            or self.source_url.scheme != "https"
            or not (self.source_url.host == "hatvp.fr" or (self.source_url.host or "").endswith(".hatvp.fr"))
        ):
            raise ValueError("Invalid action period or source URL")
        return self


class Interest(BaseModel):
    """A declared company interest with a verified Assembly actor reference."""

    model_config = ConfigDict(extra="forbid")
    actor_ref: str = Field(pattern=r"^PA[0-9]+$")
    siren: Siren
    valid_from: date
    valid_until: date
    source_url: HttpUrl
    actor_source_url: HttpUrl

    @model_validator(mode="after")
    def check_evidence(self) -> Self:
        """Reject an invalid evidence period or an insecure source.

        Returns:
            The validated declaration.

        Raises:
            ValueError: The period or sources are invalid.
        """
        if (
            self.valid_until < self.valid_from
            or any(url.scheme != "https" for url in (self.source_url, self.actor_source_url))
            or not (self.source_url.host == "hatvp.fr" or (self.source_url.host or "").endswith(".hatvp.fr"))
            or not (self.actor_source_url.host or "").endswith(".assemblee-nationale.fr")
        ):
            raise ValueError("Invalid interest period or source URL")
        return self


def query_dataset(dataset: str, limit: int, offset: int, scrutin: str | None = None) -> dict[str, Any]:
    """Read one Hémicycle page with the project credentials.

    Returns:
        The API page.

    Raises:
        ValueError: The page is incomplete or invalid.
    """
    body: dict[str, Any] = {
        "jeu": dataset,
        "limite": limit,
        "decalage": offset,
        "tri": "id" if dataset == "representants_interets" else "uid",
    }
    if dataset == "amendements":
        body["tri"] = "date_depot"
    if dataset == "scrutins":
        body["tri"] = "date_scrutin"
    if scrutin is not None:
        body["tri"] = "acteur_ref"
        body["filtres"] = [{"colonne": "scrutin_ref", "op": "eq", "valeur": scrutin}]
    headers = {
        "Authorization": f"Bearer {AppSecrets().hemicycle_api_key}",
        "Hemicycle-Version": "2026-10-01",
        "Content-Type": "application/json",
    }
    with urlopen(Request(ENDPOINT, headers=headers, data=json.dumps(body).encode()), timeout=30) as response:
        page = json.load(response)
    if not isinstance(page, dict) or not isinstance(page.get("lignes"), list) or page.get("tronque") is not False:
        raise ValueError("Invalid or truncated Hémicycle page")
    if len(page["lignes"]) > limit or any(not isinstance(row, dict) for row in page["lignes"]):
        raise ValueError("Invalid Hémicycle rows")
    return page


def fetch_rows(dataset: str, maximum: int, scrutin: str | None = None) -> list[dict[str, Any]]:
    """Read a bounded sample with explicit pagination.

    Returns:
        The rows in the sample.

    Raises:
        ValueError: Pagination does not advance.
    """
    rows: list[dict[str, Any]] = []
    offset = 0
    while len(rows) < maximum:
        page = query_dataset(dataset, min(200, maximum - len(rows)), offset, scrutin)
        rows.extend(page["lignes"])
        following = page.get("decalage_suivant")
        if not page["lignes"] or following is None:
            break
        if not isinstance(following, int) or following <= offset:
            raise ValueError("Invalid Hémicycle pagination")
        offset = following
    return rows


I1 = f"""
SELECT DISTINCT 'I1' AS rule_id, 0.3 AS score, 'low' AS confidence,
    [a.uid] AS reference_ids,
    to_json(struct_pack(organization_id := l.organization_id, text_ref := a.text_ref,
        amendment_date := a.deposited, action_from := l.valid_from, action_until := l.valid_until,
        action_source := l.source_url, parliament_source := '{ASSEMBLY}',
        note := 'Time overlap on the same text, not proof of influence.')) AS evidence
FROM influence_actions l JOIN influence_amendments a ON l.text_ref = a.text_ref
JOIN influence_organizations o ON o.id = l.organization_id
WHERE a.deposited BETWEEN l.valid_from AND l.valid_until
"""

I2 = f"""
SELECT DISTINCT 'I2' AS rule_id, 0.6 AS score, 'medium' AS confidence,
    [a.uid] AS reference_ids,
    to_json(struct_pack(actor_ref := a.actor_ref, siren := i.siren,
        declaration_source := i.source_url, actor_source := i.actor_source_url,
        parliament_source := '{ASSEMBLY}',
        note := 'The author declares an interest in a company cited in the amendment.')) AS evidence
FROM influence_interests i JOIN influence_amendments a ON i.actor_ref = a.actor_ref
WHERE a.deposited BETWEEN i.valid_from AND i.valid_until
    AND list_contains(regexp_extract_all(a.content, '(?i)\\bsiren[\\s:]*([0-9]{{9}})\\b', 1), i.siren)
"""

I3 = f"""
SELECT 'I3' AS rule_id, 1.0 AS score, 'high' AS confidence,
    list(DISTINCT m.uid ORDER BY m.uid) AS reference_ids,
    to_json(struct_pack(organization_id := o.id, siren := o.siren,
        supplier_ids := list(DISTINCT r.titulaire_id ORDER BY r.titulaire_id),
        register_source := '{HATVP}', procurement_source :=
        'https://www.data.gouv.fr/datasets/donnees-essentielles-de-la-commande-publique-consolidees-format-tabulaire',
        note := 'Exact SIREN identity, not proof of influence or wrongdoing.')) AS evidence
FROM influence_organizations o JOIN decp_raw r
    ON left(r.titulaire_id, 9) = o.siren AND r.titulaire_typeIdentifiant = 'SIRET'
JOIN decp_markets m USING (uid)
WHERE regexp_full_match(o.siren, '[0-9]{{9}}')
    AND regexp_full_match(r.titulaire_id, '[0-9]{{14}}') AND r.modification_id = 0
GROUP BY o.id, o.siren
"""


def rebuild_influence(database: Path, actions: Path | None = None, interests: Path | None = None) -> int:
    """Update reviewed evidence and rebuild indicators without API requests.

    Returns:
        The indicator count.

    Raises:
        ValueError: An evidence file is not a JSON array.
    """
    replacements = []
    for path, model, table in ((actions, Action, "influence_actions"), (interests, Interest, "influence_interests")):
        if path is not None:
            payload = json.loads(path.read_text())
            if not isinstance(payload, list):
                raise ValueError("Influence evidence must be a JSON array")
            replacements.append(
                (table, [tuple(model.model_validate(row).model_dump(mode="json").values()) for row in payload])
            )
    with duckdb.connect(str(database)) as connection:
        connection.execute("BEGIN")
        try:  # ruff: ignore[too-many-statements-in-try-clause]
            for table, rows in replacements:
                connection.execute(f"DELETE FROM {table}")
                if rows:
                    marks = ",".join("?" for _ in rows[0])
                    connection.executemany(f"INSERT INTO {table} VALUES ({marks})", rows)
            connection.execute("CREATE OR REPLACE TABLE influence_flags AS " + " UNION ALL ".join((I1, I2, I3)))
            connection.execute("""UPDATE influence_coverage SET
                action_count = (SELECT count(*) FROM influence_actions),
                interest_count = (SELECT count(*) FROM influence_interests)""")
            count = connection.execute("SELECT count(*) FROM influence_flags").fetchall()[0][0]
            connection.execute("COMMIT")
        except Exception:
            connection.execute("ROLLBACK")
            raise
    return count


def build_phase4(
    database: Path,
    actions: Path | None = None,
    interests: Path | None = None,
    amendments: int = 200,
    ballots: int = 2,
    organizations: int = 10000,
) -> int:
    """Replace influence evidence tables and indicators in one transaction.

    Returns:
        The number of influence indicators.

    Raises:
        ValueError: A sample limit is invalid.
    """
    if not 1 <= amendments <= 10000 or not 0 <= ballots <= 20 or not 1 <= organizations <= 20000:
        raise ValueError("Invalid Phase 4 sample limits")
    action_rows = (
        [row.model_dump(mode="json") for row in TypeAdapter(list[Action]).validate_json(actions.read_text())]
        if actions
        else []
    )
    interest_rows = (
        [row.model_dump(mode="json") for row in TypeAdapter(list[Interest]).validate_json(interests.read_text())]
        if interests
        else []
    )
    org_rows = fetch_rows("representants_interets", organizations)
    amendment_rows = fetch_rows("amendements", amendments)
    ballot_rows = fetch_rows("scrutins", ballots)
    votes = []
    for ballot in ballot_rows:
        uid = ballot["uid"]
        if not isinstance(uid, str):
            raise ValueError("Invalid ballot reference")
        votes.extend(fetch_rows("votes", 2000, uid))
    with duckdb.connect(str(database)) as connection:
        tables = {row[0] for row in connection.execute("SHOW TABLES").fetchall()}
        for path, table, records in (
            (actions, "influence_actions", action_rows),
            (interests, "influence_interests", interest_rows),
        ):
            if path is None and table in tables:
                result = connection.execute(f"SELECT * FROM {table}")
                columns = [column[0] for column in result.description]
                records.extend(dict(zip(columns, row, strict=True)) for row in result.fetchall())
        connection.execute("BEGIN")
        try:
            connection.execute(
                """CREATE OR REPLACE TABLE influence_organizations (
                id VARCHAR PRIMARY KEY, siren VARCHAR, name VARCHAR);
                CREATE OR REPLACE TABLE influence_amendments (
                    uid VARCHAR PRIMARY KEY, text_ref VARCHAR, actor_ref VARCHAR, deposited DATE, content VARCHAR);
                CREATE OR REPLACE TABLE influence_ballots (uid VARCHAR PRIMARY KEY, voted DATE, title VARCHAR);
                CREATE OR REPLACE TABLE influence_votes (
                    ballot_ref VARCHAR, actor_ref VARCHAR, position VARCHAR, PRIMARY KEY (ballot_ref, actor_ref));
                CREATE OR REPLACE TABLE influence_actions (
                    organization_id VARCHAR, text_ref VARCHAR, valid_from DATE, valid_until DATE, source_url VARCHAR);
                CREATE OR REPLACE TABLE influence_interests (
                    actor_ref VARCHAR, siren VARCHAR, valid_from DATE, valid_until DATE,
                    source_url VARCHAR, actor_source_url VARCHAR);
                CREATE OR REPLACE TABLE influence_coverage AS SELECT current_timestamp AS fetched_at,
                    ? AS organization_limit, ? AS amendment_limit, ? AS ballot_limit,
                    ? AS action_count, ? AS interest_count,
                    ? AS organization_count, ? AS amendment_count, ? AS ballot_count, ? AS vote_count""",
                [
                    organizations,
                    amendments,
                    ballots,
                    len(action_rows),
                    len(interest_rows),
                    len(org_rows),
                    len(amendment_rows),
                    len(ballot_rows),
                    len(votes),
                ],
            )
            for table, rows in (
                (
                    "influence_organizations",
                    [(r["id"], r.get("identifiant_national"), r["denomination"]) for r in org_rows],
                ),
                (
                    "influence_amendments",
                    [
                        (
                            r["uid"],
                            r["ref_texte_legislatif"],
                            r.get("acteur_ref"),
                            r.get("date_depot"),
                            " ".join(r.get(k) or "" for k in ("dispositif", "expose_sommaire")),
                        )
                        for r in amendment_rows
                    ],
                ),
                ("influence_ballots", [(r["uid"], r.get("date_scrutin"), r.get("titre")) for r in ballot_rows]),
                ("influence_votes", [(r["scrutin_ref"], r["acteur_ref"], r["position"]) for r in votes]),
                ("influence_actions", [tuple(r.values()) for r in action_rows]),
                ("influence_interests", [tuple(r.values()) for r in interest_rows]),
            ):
                if rows:
                    placeholders = ",".join("?" for _ in rows[0])
                    connection.executemany(f"INSERT INTO {table} VALUES ({placeholders})", rows)
            connection.execute(
                "CREATE OR REPLACE TABLE influence_flags AS " + " UNION ALL ".join((I1, I2, I3)) + "; COMMIT"
            )
        except Exception:
            connection.execute("ROLLBACK")
            raise
        return connection.execute("SELECT count(*) FROM influence_flags").fetchall()[0][0]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Load public influence evidence and build I1 to I3.")
    parser.add_argument("--database", type=Path, default=Path("decp.duckdb"))
    parser.add_argument("--actions", type=Path, help="Verified HATVP actions as a JSON array")
    parser.add_argument("--interests", type=Path, help="Verified HATVP company interests as a JSON array")
    parser.add_argument("--amendments", type=int, default=200)
    parser.add_argument("--ballots", type=int, default=2)
    parser.add_argument("--organizations", type=int, default=10000)
    parser.add_argument("--offline", action="store_true", help="Reuse source tables without API requests")
    args = parser.parse_args()
    count = (
        rebuild_influence(args.database, args.actions, args.interests)
        if args.offline
        else build_phase4(
            args.database, args.actions, args.interests, args.amendments, args.ballots, args.organizations
        )
    )
    print(f"Built {count} influence indicators. Coverage is limited to the loaded evidence.")
