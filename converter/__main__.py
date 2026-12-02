"""CLI: python -m converter <mapping.xml> [--out output/dbt_project]

Parses the XML, checks the graph, prints REVIEW and UNSUPPORTED warnings and,
with --out, writes the dbt project (code only, no data).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import graph
from .dbt_writer import convert
from .parser import parse
from .review import review


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m converter")
    ap.add_argument("xml", help="PowerCenter mapping XML export")
    ap.add_argument("--out", type=Path, help="folder for the generated dbt project")
    args = ap.parse_args(argv)

    repo = parse(args.xml)
    for m in repo.mappings:
        graph.topological_order(m)      # fails loudly on cycles / dangling connectors
    if args.out is None:
        warnings = review(repo)
        for w in warnings:
            print(w)
        print(f"{len(repo.mappings)} mapping(s), {len(warnings)} REVIEW warning(s)", file=sys.stderr)
        return 0

    models, warnings = convert(repo, args.out, repo.name or Path(args.xml).stem)
    for w in warnings:
        print(w)
    for model in models:
        for f in model.flags:
            print(f"{f} [model {model.name}]")
    print(f"wrote {len(models)} model(s) to {args.out}: "
          f"{sum(len(m.flags) for m in models)} UNSUPPORTED, {len(warnings)} REVIEW "
          f"(see {args.out / 'conversion_report.md'})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
