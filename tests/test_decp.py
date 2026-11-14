"""Checks for the DECP Parquet load."""

import io
import json
from pathlib import Path
from unittest.mock import patch

import duckdb
import pytest

from diaphanous_lex.decp import download_decp, load_decp


def test_load_decp_replaces_rows_and_preserves_data_on_error(tmp_path: Path) -> None:
    """A failed load must not erase the last valid table."""
    parquet = tmp_path / "decp.parquet"
    database = tmp_path / "decp.duckdb"
    with duckdb.connect() as connection:
        connection.execute("COPY (SELECT 'market-1' AS uid, 123 AS montant) TO ? (FORMAT PARQUET)", [str(parquet)])
    assert load_decp(parquet, database) == 1
    assert load_decp(parquet, database) == 1

    with duckdb.connect() as connection:
        connection.execute("COPY (SELECT 123 AS montant) TO ? (FORMAT PARQUET)", [str(parquet)])
    with pytest.raises(ValueError, match="uid"):
        load_decp(parquet, database)
    with pytest.raises(ValueError, match="Parquet file"):
        load_decp(tmp_path / "absent.parquet", database)
    parquet.write_bytes(b"not a Parquet file")
    with pytest.raises(duckdb.Error):
        load_decp(parquet, database)
    with duckdb.connect(str(database), read_only=True) as connection:
        assert connection.execute("SELECT uid, montant FROM decp_raw").fetchall() == [("market-1", 123)]


def test_download_decp_selects_resource_and_preserves_file_on_failure(tmp_path: Path) -> None:
    """The download must use the right resource and keep the last valid file."""
    source = tmp_path / "source.parquet"
    target = tmp_path / "decp.parquet"
    with duckdb.connect() as connection:
        connection.execute("COPY (SELECT 'market-1' AS uid) TO ? (FORMAT PARQUET)", [str(source)])
    content = source.read_bytes()
    url = "https://static.data.gouv.fr/resources/decp.parquet"
    resource = {"title": "decp.parquet", "format": "parquet", "url": url, "filesize": len(content)}

    def metadata(item: dict[str, str | int]) -> io.BytesIO:
        return io.BytesIO(json.dumps({"resources": [{"title": "other.parquet"}, item]}).encode())

    with patch("diaphanous_lex.decp.urlopen", side_effect=[metadata(resource), io.BytesIO(content)]) as open_url:
        assert download_decp(target) == target
        assert open_url.call_args_list[1].args[0].full_url == url
    assert target.read_bytes() == content

    with (
        patch("diaphanous_lex.decp.urlopen", side_effect=[metadata(resource), io.BytesIO(content[:-1])]),
        pytest.raises(ValueError, match="Incomplete"),
    ):
        download_decp(target)
    assert target.read_bytes() == content

    with (
        patch("diaphanous_lex.decp.urlopen", side_effect=[metadata(resource), io.BytesIO(b"x" * len(content))]),
        pytest.raises(duckdb.Error),
    ):
        download_decp(target)
    assert target.read_bytes() == content

    resource["url"] = "https://other.example/decp.parquet"
    with patch("diaphanous_lex.decp.urlopen", side_effect=[metadata(resource)]), pytest.raises(ValueError, match="URL"):
        download_decp(target)
    assert target.read_bytes() == content
