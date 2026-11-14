# Prepare development and load procurement data

## Install the dependencies

Use Python 3.14 or later and uv 0.11.0 or later. Run commands from the repository root:

```bash
uv sync
make ci
```

`uv sync` installs all dependency groups by default. `make ci` runs Ruff checks, format checks, Pyrefly, and pytest. Use `make lint`, `make typecheck`, or `make tests` for a separate check.

Optional local commit checks use the existing configuration:

```bash
uv run prek install
```

The commit checks run lint, format, and type checks. They do not run pytest. Run `sh scripts/check-agent-sync.sh` after changes to agent instructions or their adapters.

## Configure API access

Phase 0 and Phase 1 need no API key. Phase 2 needs `HEMICYCLE_API_KEY` only when it requests company data. Phase 4 needs the key for its source requests.

Set `HEMICYCLE_API_KEY` in the process environment or in `conf/secrets.env`:

```dotenv
HEMICYCLE_API_KEY=replace-with-your-key
```

An environment value takes priority over the file value. `AppSecrets` reads the file relative to the current directory. Keep the key private and do not commit it. Git ignores `conf/secrets.env`.

The nightly installer does not copy your shell environment. Use the secrets file or configure the cron environment for unattended API access.

## Load DECP

The default command downloads the current Parquet resource from the DECP dataset:

```bash
uv run python -m diaphanous_lex.decp --database decp.duckdb
```

Allow enough disk space for the source file, its temporary download, and the DuckDB tables. The consolidated source can exceed one gigabyte. The command replaces `decp.parquet` only after size, schema, and read checks succeed.

To use an existing file without a download:

```bash
uv run python -m diaphanous_lex.decp /path/to/decp.parquet --database decp.duckdb
```

The load replaces `decp_raw` in a transaction. An invalid file does not replace the previous table. The loader needs `uid`, but later phases need the procurement columns from the consolidated DECP schema.

## Build procurement indicators

Run Phase 1 after each source load:

```bash
uv run python -m diaphanous_lex.phase1 --database decp.duckdb
```

Run Phase 2 after Phase 1:

```bash
uv run python -m diaphanous_lex.phase2 --database decp.duckdb
```

Phase 2 downloads the NAF–CPV CSV and requests at most 25 company records. It selects suppliers with Phase 1 indicators. It reuses company cache entries for 30 days and limits requests to seven per second.

For a run without network access, supply both source files and disable company requests:

```bash
uv run python -m diaphanous_lex.decp /path/to/decp.parquet --database decp.duckdb
uv run python -m diaphanous_lex.phase1 --database decp.duckdb
uv run python -m diaphanous_lex.phase2 --database decp.duckdb --probabilities /path/to/probabilites-naf-cpv.csv --max-suppliers 0
```

A zero supplier limit does not disable the CSV download without `--probabilities`. P5 and P7 still use existing cache entries, including old entries. A new empty cache gives no P5 or P7 indicators.

## Select the next task

- Use the [nightly alert guide](nightly-alerts.md) for saved watches and cron.
- Use the [Phase 4 reference](../reference/phase4.md) for influence sources and reviewed evidence.
- Use the [case report guide](phase5-case.md) for local HTML export.
- Read the [command reference](../reference/commands.md) for options and defaults.
- Read the [data and evidence explanation](../explanation/data-and-evidence.md) before source review.

## Resolve common errors

| Error or symptom | Action |
|---|---|
| A required table does not exist | Run the prerequisite phases against the same database path. |
| `HEMICYCLE_API_KEY` validation fails | Set the key or use `--max-suppliers 0` for Phase 2 or Phase 3. Phase 4 still needs a key. |
| A download fails | Retain the previous source file and retry. Use an explicit local path to avoid a new download. |
| DuckDB reports a lock conflict | Stop other writers and close database sessions before the next run. |
| No P5 or P7 indicators appear | Check cache coverage. No indicator does not prove that no relevant company link exists. |

Do not run manual updates and the nightly job at the same time. Stop database access before you copy the database for backup.
