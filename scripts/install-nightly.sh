#!/bin/sh
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
if [ ! -x "$root/.venv/bin/python" ]; then
    printf 'Run uv sync before you install the nightly job.\n' >&2
    exit 1
fi
case "$root" in
    *"'"*|*'%'*|*'
'*)
        printf 'The project path has a character that cron cannot use safely.\n' >&2
        exit 1
        ;;
esac

if existing=$(LC_ALL=C crontab -l 2>&1); then
    :
else
    case "$existing" in
        *'no crontab'*) existing='' ;;
        *) printf '%s\n' "$existing" >&2; exit 1 ;;
    esac
fi

marker='# diaphanous-lex phase3'
if printf '%s\n' "$existing" | grep -Fq "$marker"; then
    printf 'The nightly job is already in the crontab.\n'
    exit 0
fi

entry="0 3 * * * cd '$root' && .venv/bin/python -m diaphanous_lex.phase3 >> nightly.log 2>&1 $marker"
{
    if [ -n "$existing" ]; then
        printf '%s\n' "$existing"
    fi
    printf '%s\n' "$entry"
} | crontab -
printf 'The nightly job runs at 03:00 local time.\n'
