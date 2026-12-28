"""Command line entry point: audit the fleet inventory and its runbooks."""

from __future__ import annotations

import argparse
import json
import sys

from .audit import SEVERITIES, Audit, audit
from .inventory import InventoryError, load_inventory

EXIT_CLEAN = 0
EXIT_INPUT_ERROR = 1
EXIT_FINDINGS = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fleet",
        description="Audit Fleet Application Management fleets, targets and runbooks before a maintenance run.",
    )
    parser.add_argument("inventory", help="JSON inventory of targets, runbooks and fleets")
    parser.add_argument("--fail-on", choices=SEVERITIES,
                        help="exit 2 when a finding at or above this severity exists")
    parser.add_argument("--json", action="store_true", help="print JSON instead of a table")
    return parser


def render(result: Audit) -> str:
    lines = [
        f"{len(result.views)} fleet(s), {result.managed_targets} managed target(s), "
        f"{len(result.writing_fleets)} fleet(s) that write",
        "",
    ]
    for view in result.views:
        fleet = view.fleet
        runbook = view.runbook.name if view.runbook else f"{fleet.runbook} (not defined)"
        schedule = fleet.schedule or "no schedule"
        lines.append(
            f"  {fleet.name:<14} {fleet.environment:<15} {len(view.targets)} target(s) in "
            f"{', '.join(view.domains) or 'no domain'}"
        )
        lines.append(f"  {'':<14} runbook {runbook}, {schedule}")
    if result.unmanaged:
        lines.append("")
        lines.append("unmanaged targets: " + ", ".join(target.name for target in result.unmanaged))
    lines.append("")
    if not result.findings:
        lines.append("no findings: every target is covered once, and every writing runbook is gated and reversible")
        return "\n".join(lines)
    lines.append(f"{len(result.findings)} finding(s):")
    for finding in result.findings:
        lines.append(f"  {finding.severity:6} {finding.code}  {finding.subject}: {finding.message}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        inventory = load_inventory(args.inventory)
        result = audit(inventory)
    except (InventoryError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_INPUT_ERROR

    if args.json:
        print(json.dumps(result.as_dict(), indent=2))
    else:
        print(render(result))

    if args.fail_on and result.at_or_above(args.fail_on):
        return EXIT_FINDINGS
    return EXIT_CLEAN


if __name__ == "__main__":
    raise SystemExit(main())
