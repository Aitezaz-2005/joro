"""Check that Supabase migration files follow the CLI naming pattern.

Accepted names: ``<14-digit timestamp>_<snake_case_name>.sql``.
``.gitkeep`` is ignored. An empty migrations directory passes.
Uses only the Python standard library.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable
from pathlib import Path

MIGRATION_NAME_PATTERN = re.compile(r"^\d{14}_[a-z0-9_]+\.sql$")
IGNORED_NAMES = frozenset({".gitkeep"})
DEFAULT_DIR = Path(__file__).resolve().parent.parent / "supabase" / "migrations"


def is_valid_migration_name(name: str) -> bool:
    """Return True when ``name`` matches the migration naming pattern."""
    # `$` matches before a trailing newline, so use fullmatch semantics explicitly.
    return MIGRATION_NAME_PATTERN.fullmatch(name) is not None and "\n" not in name


def find_invalid_names(names: Iterable[str]) -> list[str]:
    """Return the names that are not valid migrations, ignoring ``.gitkeep``."""
    return [n for n in names if n not in IGNORED_NAMES and not is_valid_migration_name(n)]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    directory = Path(args[0]) if args else DEFAULT_DIR
    if not directory.is_dir():
        print(f"Migrations directory not found: {directory}", file=sys.stderr)
        return 1
    invalid = find_invalid_names(sorted(p.name for p in directory.iterdir()))
    if invalid:
        print("Invalid migration filenames (expected <14-digit timestamp>_<name>.sql):", file=sys.stderr)
        for name in invalid:
            print(f"  {name}", file=sys.stderr)
        return 1
    print("Migration filenames OK.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
