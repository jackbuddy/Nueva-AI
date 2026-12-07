"""Privacy gates shared by every ingestion stage that reads files or pages a person or a crawler hands us.

Everything indexed is queryable through the public chat, so student-level data must never be saved. Before this module the rules were
scattered and uneven: roster tabs were skipped only in `.xlsx` files read by manual_import, and `private_terms.txt` was applied only to
Nexus pages. A roster saved as `.csv`, or a public Google Sheet holding an advisee list, went straight into the index. The same
functions now cover manual files, Google Docs/Sheets and Nexus pages.

The chunker already had a second, broader gate for Google Sheets (sheets.is_sensitive: any header with e-mail or phone, title words such as roster or
transcript for every source); it stays as the last line of defence at chunk time. This module stops the data earlier, for sources that gate never saw.

Deliberately narrow: a table whose own title or header row says it lists students, and the owner's `private_terms.txt` (names, student IDs,
class sections). The broader content heuristics in `guard.student_data_reason` are NOT applied to whole pages: they flag handbook policy text
about discipline or health, so they stay where they work on small units (emails, shared sheets, indexed chunks in scripts/audit_data.py).
"""
import csv
import io
import re

from . import config

# Spreadsheet tabs that hold individual students (advisee lists, rosters, name lists) are never indexed, even if they are left in the export.
SKIP_TAB_TITLE = re.compile(r"advisee|roster|student (list|names?)|class list|attendance|grades?\b|medical|diploma", re.I)
SKIP_TAB_HEADER = re.compile(r"advisee|student\s*(last|first|name|id)|^students?$", re.I)


def private_terms() -> list[str]:
    """One lowercase term per line of data/pipeline/private_terms.txt (gitignored): a person's name, class sections, student IDs ..."""
    f = config.DATA_DIR / "private_terms.txt"
    return [t.strip().lower() for t in f.read_text(encoding="utf-8").splitlines() if t.strip()] if f.exists() else []


def has_private_term(text: str, terms: list[str]) -> bool:
    low = (text or "").lower()
    return any(t in low for t in terms)


def roster_table(rows: list[list[str]], title: str = "") -> bool:
    """True when a table's title or one of its first three rows says it lists students ('Advisee', 'Student Last', 'Roster', ...)."""
    if title and SKIP_TAB_TITLE.search(title):
        return True
    return any(SKIP_TAB_HEADER.search(c) for r in rows[:3] for c in r if c)


def csv_rows(text: str) -> list[list[str]]:
    """Rows of a CSV text, empty rows dropped. A malformed file yields what could be read."""
    try:
        return [[c.strip() for c in r] for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
    except csv.Error:
        return [[c.strip() for c in l.split(",")] for l in text.splitlines() if l.strip()]
