"""Load a DECP Parquet file into DuckDB."""

import argparse
import json
import shutil
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

import duckdb

DATASET = (
    "https://www.data.gouv.fr/api/1/datasets/donnees-essentielles-de-la-commande-publique-consolidees-format-tabulaire/"
)


def download_decp(target: Path) -> Path:
    """Get the current DECP Parquet file from the dataset.

    Returns:
        The path to the file.

    Raises:
        ValueError: The dataset has no valid DECP Parquet resource.
    """
    with urlopen(Request(DATASET, headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as response:
        resources = json.load(response)["resources"]
    matches = [r for r in resources if r.get("title") == "decp.parquet" and r.get("format") == "parquet"]
    if len(matches) != 1:
        raise ValueError("Expected one DECP Parquet resource")
    resource = matches[0]
    url = resource["url"]
    location = urlsplit(url)
    if location.scheme != "https" or location.hostname != "static.data.gouv.fr" or location.port is not None:
        raise ValueError("Invalid DECP resource URL")

    with tempfile.NamedTemporaryFile(
        dir=target.parent, prefix=f".{target.name}.", suffix=".parquet", delete=False
    ) as output:
        temporary = Path(output.name)
    try:
        with (
            urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as response,
            temporary.open("wb") as output,
        ):
            shutil.copyfileobj(response, output)
        if temporary.stat().st_size != resource["filesize"]:
            raise ValueError("Incomplete DECP download")
        with duckdb.connect() as connection:
            if "uid" not in {
                row[0]
                for row in connection.execute("DESCRIBE SELECT * FROM read_parquet(?)", [str(temporary)]).fetchall()
            }:
                raise ValueError("DECP input has no uid column")
            connection.execute("SELECT count(*) FROM read_parquet(?)", [str(temporary)]).fetchall()
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def load_decp(parquet: Path, database: Path) -> int:
    """Replace the raw DECP table.

    Returns:
        The number of rows in the table.

    Raises:
        ValueError: The file is not Parquet or has no uid column.
    """
    if not parquet.is_file() or parquet.suffix.lower() != ".parquet":
        raise ValueError(f"DECP input must be a Parquet file: {parquet}")

    with duckdb.connect(str(database)) as connection:
        connection.execute("BEGIN")
        try:
            connection.execute("CREATE OR REPLACE TABLE decp_raw AS SELECT * FROM read_parquet(?)", [str(parquet)])
            if "uid" not in {row[0] for row in connection.execute("DESCRIBE decp_raw").fetchall()}:
                raise ValueError("DECP input has no uid column")
            count = connection.execute("SELECT count(*) FROM decp_raw").fetchall()[0][0]
            connection.execute("COMMIT")
        except Exception:
            connection.execute("ROLLBACK")
            raise
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Load a DECP Parquet file into DuckDB.")
    parser.add_argument(
        "parquet", type=Path, nargs="?", help="Local DECP Parquet file. Omit to download the current file."
    )
    parser.add_argument("--database", type=Path, default=Path("decp.duckdb"), help="DuckDB file")
    args = parser.parse_args()
    parquet = args.parquet if args.parquet is not None else download_decp(Path("decp.parquet"))
    print(f"Loaded {load_decp(parquet, args.database)} DECP rows into {args.database}")
