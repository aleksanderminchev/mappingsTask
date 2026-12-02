"""Guards for text that travels from the XML into generated SQL and YAML.

The generated models are static SQL: no data value is ever put into SQL text,
so there is nothing to parameterise at runtime. The risk is the XML itself:
names, literals and descriptions are copied into .sql/.yml files, and dbt runs
those files through Jinja before executing them. So:

- identifiers must match a strict pattern, or conversion fails;
- string literals are escaped ('' for '), and literals holding Jinja
  delimiters are refused (Jinja would execute them, even inside quotes);
- free text written into comments, YAML, reports or the terminal is
  flattened to one line, control characters (incl. ANSI escapes) removed,
  and Jinja delimiters broken up;
- raw SQL properties from the XML (SQL overrides, filters, pre/post SQL) are
  never copied (see sqlgen.py).
See docs/09_security_review.md.
"""
from __future__ import annotations

import re

import duckdb

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_$#]*\Z")
_PLAIN = re.compile(r"[a-z_][a-z0-9_]*\Z")
_JINJA = re.compile(r"\{\{|\{%|\{#|\}\}|%\}|#\}")
_CONTROL = re.compile("[\x00-\x1f\x7f-\x9f  ]")
_RESERVED = {r[0] for r in duckdb.execute(
    "select keyword_name from duckdb_keywords() where keyword_category <> 'unreserved'").fetchall()}


class UnsafeName(ValueError):
    """A name in the XML that cannot be used as a SQL identifier."""


def check_name(name: str) -> str:
    if not _IDENT.match(name or ""):
        raise UnsafeName(f"refusing to use {safe_text(repr(name))[:80]} as an identifier "
                         "(allowed: letters, digits, _, $, #; must start with a letter or _)")
    return name


def ident(name: str) -> str:
    """XML name → DuckDB identifier (lower case; quoted only when needed)."""
    low = check_name(name).lower()
    if _PLAIN.match(low) and low not in _RESERVED:
        return low
    return '"' + low.replace('"', '""') + '"'


def has_jinja(text: str) -> bool:
    return bool(_JINJA.search(text))


def safe_text(text: str) -> str:
    """Free text for a one-line comment, YAML, a report or the terminal."""
    flat = " ".join(_CONTROL.sub(" ", str(text)).split())
    return _JINJA.sub(lambda m: m.group()[0] + " " + m.group()[1], flat)
