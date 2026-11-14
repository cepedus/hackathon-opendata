# Publish nightly procurement alerts

## Create the first watch

[Install the dependencies and configure API access](development.md) first. Run commands from the repository root. Phase 3 downloads both source files, loads DECP, builds P1 to P7 and P9, records changes, and exports RSS files.

```bash
uv run python -m diaphanous_lex.phase3 --database decp.duckdb --watch buyer:12345678901234
```

Replace the example SIRET with your buyer identifier. The first successful alert run saves all current indicators as a baseline. It creates an empty RSS feed and no alerts for existing indicators.

Use repeated `--watch` options to save several selectors:

```bash
uv run python -m diaphanous_lex.phase3 --watch buyer:12345678901234 --watch siren:987654321 --watch department:75 --watch cpv:12345678
```

Later runs use saved watches without `--watch`. New watches do not create alerts for indicators that the database already knows. Register watches before the changes that you need to monitor.

## Use local sources

To avoid all network requests:

```bash
uv run python -m diaphanous_lex.phase3 --database decp.duckdb --decp /path/to/decp.parquet --probabilities /path/to/probabilites-naf-cpv.csv --max-suppliers 0 --feeds feeds
```

Both file options are necessary to prevent downloads. The zero supplier limit prevents company API calls, but existing cache data still applies.

## Install the schedule

```bash
sh scripts/install-nightly.sh
crontab -l
```

The installer adds one job at 03:00 local time and retains other jobs. A second installation does not add another job with the same marker. The computer must be on at that time.

The job enters the repository root and uses `.venv/bin/python`. It uses the default database, source downloads, feed directory, and supplier limit. It does not run Phase 4 or export HTML reports.

Check `nightly.log` after the first scheduled run:

```bash
tail -n 50 nightly.log
```

Use `crontab -e` to change the time, add local source options, or remove the job. Change only the entry with `# diaphanous-lex phase3`. An existing marker prevents the installer from repairing or replacing that entry.

## Read the feeds

Each watch has a file such as `feeds/buyer-12345678901234.xml`. Each file contains at most the latest 100 stored alerts for that watch. The database retains older alerts.

The command writes local RSS files only. It does not serve HTTP, send email, or deliver webhooks. Import a file into a reader that supports local feeds, or publish it through your own file server after data review.

An alert identifies a new rule result, not necessarily a new contract. A change to the evidence or market list can create an alert for an existing contract. Repeated unchanged results do not create duplicate alerts.

The [command reference](../reference/commands.md) defines selector formats. The [procurement reference](../reference/procurement.md) lists alert tables and rule evidence.

## Recover feed output

Alert storage completes before RSS export. If feed export fails, correct the directory permissions and export the saved alerts without another source refresh:

```bash
uv run python - <<'PY'
from pathlib import Path

from diaphanous_lex.phase3 import write_feeds

write_feeds(Path("decp.duckdb"), Path("feeds"))
PY
```

Each feed replaces its previous file only after its temporary file is complete. A failure can leave some feeds older than others. The export command safely repeats the file writes.

## Remove a watch

The CLI has no watch removal option. Stop scheduled updates, then delete only the selector from `watchlists`:

```bash
uv run python - <<'PY'
import duckdb

with duckdb.connect("decp.duckdb") as connection:
    connection.execute(
        "DELETE FROM watchlists WHERE kind = ? AND value = ?",
        ["buyer", "12345678901234"],
    )
PY
```

This action retains alert history and global seen state. Remove the corresponding RSS file separately if necessary. Resume scheduled updates after the database connection closes.

## Add BOAMP comparison

Add `--boamp-limit 200 --decp-as-of YYYY-MM-DD` to a manual Phase 3 command to fetch eligible BOAMP awards. Use the actual coverage date of the loaded DECP snapshot. Use `--boamp /path/to/awards.json` instead of the fetch limit for local input.

The default grace period is 60 days. Change it with `--grace-days`. The default cron entry does not enable BOAMP, so edit it separately for scheduled comparison.

A Phase 3 run without BOAMP options does not create P8 alerts from stored comparisons. Existing BOAMP tables remain available for reports. See the [BOAMP reference](../reference/boamp.md) for supported fields and snapshot limits.

Do not interpret a missing alert as proof of complete procurement coverage.
