"""Audit fleet coverage, credentials and the runbooks a fleet will run."""

from __future__ import annotations

from dataclasses import dataclass

from .inventory import Fleet, Inventory, Runbook, Target

SEVERITIES = ("low", "medium", "high")
_RANK = {name: position for position, name in enumerate(SEVERITIES)}

RULES = {
    "FLT001": ("a target belongs to no fleet", "high"),
    "FLT002": ("a target is maintained by more than one fleet", "high"),
    "FLT003": ("a fleet has no credential", "high"),
    "FLT004": ("a fleet names a runbook that is not defined", "medium"),
    "FLT005": ("a runbook writes without a rollback", "medium"),
    "FLT006": ("a runbook writes without an approval gate", "medium"),
    "FLT007": ("a production fleet has no schedule", "medium"),
    "FLT008": ("every target in a fleet sits in one availability domain", "low"),
    "FLT009": ("a fleet holds a single target", "low"),
}


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str
    subject: str
    message: str

    def as_row(self) -> dict:
        return {
            "code": self.code,
            "severity": self.severity,
            "subject": self.subject,
            "message": self.message,
        }


@dataclass(frozen=True)
class FleetView:
    """One fleet with its targets and runbook resolved."""

    fleet: Fleet
    targets: tuple[Target, ...]
    runbook: Runbook | None

    @property
    def domains(self) -> tuple[str, ...]:
        return tuple(sorted({target.availability_domain for target in self.targets}))

    @property
    def writes(self) -> bool:
        return self.runbook is not None and self.runbook.writes

    @property
    def destructive_steps(self) -> int:
        return len(self.runbook.destructive_steps) if self.runbook is not None else 0


@dataclass(frozen=True)
class Audit:
    views: tuple[FleetView, ...]
    unmanaged: tuple[Target, ...]
    shared: tuple[tuple[str, tuple[str, ...]], ...]
    findings: tuple[Finding, ...]

    @property
    def counts(self) -> dict[str, int]:
        counts = {name: 0 for name in SEVERITIES}
        for finding in self.findings:
            counts[finding.severity] += 1
        return counts

    @property
    def managed_targets(self) -> int:
        """Distinct targets that at least one fleet holds."""

        return len({target.name for view in self.views for target in view.targets})

    @property
    def writing_fleets(self) -> tuple[FleetView, ...]:
        return tuple(view for view in self.views if view.writes)

    def at_or_above(self, severity: str) -> list[Finding]:
        floor = _RANK[severity]
        return [item for item in self.findings if _RANK[item.severity] >= floor]

    def as_dict(self) -> dict:
        return {
            "managed_targets": self.managed_targets,
            "unmanaged": [target.name for target in self.unmanaged],
            "shared": [{"target": name, "fleets": list(fleets)} for name, fleets in self.shared],
            "fleets": [
                {
                    "fleet": view.fleet.name,
                    "environment": view.fleet.environment,
                    "targets": [target.name for target in view.targets],
                    "domains": list(view.domains),
                    "runbook": view.runbook.name if view.runbook else None,
                    "destructive_steps": view.destructive_steps,
                    "schedule": view.fleet.schedule,
                }
                for view in self.views
            ],
            "counts": self.counts,
            "findings": [finding.as_row() for finding in self.findings],
        }


def _views(inventory: Inventory) -> tuple[FleetView, ...]:
    views: list[FleetView] = []
    for fleet in inventory.fleets:
        targets = tuple(
            target for name in fleet.targets if (target := inventory.target(name)) is not None
        )
        views.append(FleetView(fleet, targets, inventory.runbook(fleet.runbook)))
    return tuple(views)


def _coverage(inventory: Inventory) -> tuple[tuple[Target, ...], tuple[tuple[str, tuple[str, ...]], ...]]:
    """Targets in no fleet, and targets in more than one writing fleet."""

    owners: dict[str, list[str]] = {target.name: [] for target in inventory.targets}
    for fleet in inventory.fleets:
        runbook = inventory.runbook(fleet.runbook)
        writes = runbook is not None and runbook.writes
        for name in fleet.targets:
            if name in owners:
                if writes:
                    owners[name].append(fleet.name)
                else:
                    owners[name].append(f"{fleet.name} (read only)")
    unmanaged = tuple(target for target in inventory.targets if not owners[target.name])
    shared = tuple(
        (name, tuple(fleets))
        for name, fleets in owners.items()
        if len([item for item in fleets if not item.endswith("(read only)")]) > 1
    )
    return unmanaged, shared


def audit(inventory: Inventory) -> Audit:
    """Check every fleet and runbook, then sort what needs attention."""

    views = _views(inventory)
    unmanaged, shared = _coverage(inventory)
    findings: list[Finding] = []

    for target in unmanaged:
        findings.append(
            Finding(
                "FLT001",
                RULES["FLT001"][1],
                target.name,
                "is in the target inventory but in no fleet, so no runbook will ever reach it",
            )
        )
    for name, fleets in shared:
        listed = ", ".join(fleets)
        findings.append(
            Finding(
                "FLT002",
                RULES["FLT002"][1],
                name,
                f"is maintained by {listed}, so two runbooks write to it and the second one patches a host "
                f"the first is still rebooting",
            )
        )

    for view in views:
        fleet = view.fleet
        if not fleet.credential:
            findings.append(
                Finding(
                    "FLT003",
                    RULES["FLT003"][1],
                    fleet.name,
                    "has no credential, so every task against its targets fails at sign-in",
                )
            )
        if view.runbook is None:
            findings.append(
                Finding(
                    "FLT004",
                    RULES["FLT004"][1],
                    fleet.name,
                    f"runs {fleet.runbook}, which is not in the runbook list, so nobody can read what it does",
                )
            )
        if fleet.environment == "PRODUCTION" and not fleet.schedule:
            findings.append(
                Finding(
                    "FLT007",
                    RULES["FLT007"][1],
                    fleet.name,
                    "is a production fleet with no schedule, so its maintenance only happens when someone remembers",
                )
            )
        if len(view.targets) > 1 and len(view.domains) == 1:
            findings.append(
                Finding(
                    "FLT008",
                    RULES["FLT008"][1],
                    fleet.name,
                    f"holds all {len(view.targets)} target(s) in {view.domains[0]}, so one domain outage stops the service",
                )
            )
        if len(view.targets) == 1:
            findings.append(
                Finding(
                    "FLT009",
                    RULES["FLT009"][1],
                    fleet.name,
                    f"holds a single target ({view.targets[0].name}), which is a schedule entry rather than a fleet",
                )
            )

    for runbook in inventory.runbooks:
        if not runbook.writes:
            continue
        if not runbook.rollback:
            findings.append(
                Finding(
                    "FLT005",
                    RULES["FLT005"][1],
                    runbook.name,
                    f"has {len(runbook.destructive_steps)} step(s) that change the host and no rollback workflow",
                )
            )
        if not runbook.approval_required:
            findings.append(
                Finding(
                    "FLT006",
                    RULES["FLT006"][1],
                    runbook.name,
                    f"runs {len(runbook.destructive_steps)} changing step(s) without an approval gate",
                )
            )

    findings.sort(key=lambda finding: (-_RANK[finding.severity], finding.code, finding.subject))
    return Audit(views, unmanaged, shared, tuple(findings))
