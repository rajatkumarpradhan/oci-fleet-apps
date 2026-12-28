"""Read the fleet inventory and refuse anything it cannot trust."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

ENVIRONMENTS = ("PRODUCTION", "NON_PRODUCTION", "STAGING")


class InventoryError(ValueError):
    """Raised when the fleet inventory cannot be read."""


@dataclass(frozen=True)
class Target:
    """One managed instance a fleet can act on."""

    name: str
    availability_domain: str


@dataclass(frozen=True)
class Step:
    """One task in a runbook."""

    name: str
    destructive: bool


@dataclass(frozen=True)
class Runbook:
    """The steps a fleet runs, and whether they can be undone or gated."""

    name: str
    steps: tuple[Step, ...]
    rollback: bool
    approval_required: bool

    @property
    def destructive_steps(self) -> tuple[Step, ...]:
        return tuple(step for step in self.steps if step.destructive)

    @property
    def writes(self) -> bool:
        """Whether the runbook changes anything on the target."""

        return bool(self.destructive_steps)


@dataclass(frozen=True)
class Fleet:
    """A fleet, its schedule and the targets it owns."""

    name: str
    environment: str
    credential: bool
    runbook: str
    schedule: str
    targets: tuple[str, ...]


@dataclass(frozen=True)
class Inventory:
    """Every target, runbook and fleet the run knows about."""

    targets: tuple[Target, ...]
    runbooks: tuple[Runbook, ...]
    fleets: tuple[Fleet, ...]

    def target(self, name: str) -> Target | None:
        for item in self.targets:
            if item.name == name:
                return item
        return None

    def runbook(self, name: str) -> Runbook | None:
        for item in self.runbooks:
            if item.name == name:
                return item
        return None


def _require(payload: dict, key: str, where: str):
    if key not in payload:
        raise InventoryError(f"{where} is missing {key}")
    return payload[key]


def _text(value, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InventoryError(f"{where} must be a non-empty string")
    return value.strip()


def _flag(value, where: str) -> bool:
    if not isinstance(value, bool):
        raise InventoryError(f"{where} must be true or false")
    return value


def _schedule(value, where: str) -> str:
    text = value.strip() if isinstance(value, str) else value
    if not isinstance(text, str):
        raise InventoryError(f"{where} must be a string")
    if text == "":
        return ""
    if len(text.split()) != 5:
        raise InventoryError(f"{where} must be five cron fields or empty, not {text!r}")
    return text


def _target(payload: dict, position: int) -> Target:
    where = f"target {position}"
    name = _text(_require(payload, "name", where), f"{where} name")
    domain = _text(payload.get("availability_domain", "AD-1"), f"{name} availability_domain")
    return Target(name, domain)


def _step(payload: dict, runbook: str, position: int) -> Step:
    where = f"step {position} of runbook {runbook}"
    if not isinstance(payload, dict):
        raise InventoryError(f"{where} must be a JSON object")
    name = _text(_require(payload, "name", where), f"{where} name")
    return Step(name, _flag(payload.get("destructive", False), f"{name} destructive"))


def _runbook(payload: dict, position: int) -> Runbook:
    where = f"runbook {position}"
    name = _text(_require(payload, "name", where), f"{where} name")
    raw_steps = _require(payload, "steps", f"runbook {name}")
    if not isinstance(raw_steps, list) or not raw_steps:
        raise InventoryError(f"runbook {name} needs a non-empty steps list")
    steps = tuple(_step(entry, name, index) for index, entry in enumerate(raw_steps, start=1))
    names = [step.name for step in steps]
    if len(set(names)) != len(names):
        raise InventoryError(f"runbook {name} has two steps with the same name")
    return Runbook(
        name=name,
        steps=steps,
        rollback=_flag(payload.get("rollback", False), f"{name} rollback"),
        approval_required=_flag(payload.get("approval_required", False), f"{name} approval_required"),
    )


def _fleet(payload: dict, position: int, known_targets: set[str]) -> Fleet:
    where = f"fleet {position}"
    name = _text(_require(payload, "name", where), f"{where} name")
    environment = _text(_require(payload, "environment", f"fleet {name}"), f"{name} environment").upper()
    if environment not in ENVIRONMENTS:
        raise InventoryError(f"{name} environment must be one of {', '.join(ENVIRONMENTS)}")
    runbook = _text(_require(payload, "runbook", f"fleet {name}"), f"{name} runbook")
    raw_targets = payload.get("targets", [])
    if not isinstance(raw_targets, list):
        raise InventoryError(f"{name} targets must be a list")
    targets: list[str] = []
    for entry in raw_targets:
        target = _text(entry, f"{name} target")
        if target not in known_targets:
            raise InventoryError(f"{name} lists {target}, which is not in the target inventory")
        if target in targets:
            raise InventoryError(f"{name} lists {target} twice")
        targets.append(target)
    return Fleet(
        name=name,
        environment=environment,
        credential=_flag(payload.get("credential", False), f"{name} credential"),
        runbook=runbook,
        schedule=_schedule(payload.get("schedule", ""), f"{name} schedule"),
        targets=tuple(targets),
    )


def load_inventory(path: str | Path) -> Inventory:
    """Read the fleet inventory from a JSON file."""

    try:
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
    except json.JSONDecodeError as exc:
        raise InventoryError(f"the inventory is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise InventoryError("the inventory must be a JSON object")

    raw_targets = _require(payload, "targets", "the inventory")
    raw_runbooks = _require(payload, "runbooks", "the inventory")
    raw_fleets = _require(payload, "fleets", "the inventory")
    if not isinstance(raw_targets, list) or not raw_targets:
        raise InventoryError("the inventory needs a non-empty targets list")
    if not isinstance(raw_runbooks, list) or not raw_runbooks:
        raise InventoryError("the inventory needs a non-empty runbooks list")
    if not isinstance(raw_fleets, list) or not raw_fleets:
        raise InventoryError("the inventory needs a non-empty fleets list")

    targets: list[Target] = []
    seen_targets: set[str] = set()
    for position, entry in enumerate(raw_targets, start=1):
        if not isinstance(entry, dict):
            raise InventoryError(f"target {position} must be a JSON object")
        target = _target(entry, position)
        if target.name in seen_targets:
            raise InventoryError(f"target {target.name} appears twice")
        seen_targets.add(target.name)
        targets.append(target)

    runbooks: list[Runbook] = []
    seen_runbooks: set[str] = set()
    for position, entry in enumerate(raw_runbooks, start=1):
        if not isinstance(entry, dict):
            raise InventoryError(f"runbook {position} must be a JSON object")
        runbook = _runbook(entry, position)
        if runbook.name in seen_runbooks:
            raise InventoryError(f"runbook {runbook.name} appears twice")
        seen_runbooks.add(runbook.name)
        runbooks.append(runbook)

    fleets: list[Fleet] = []
    seen_fleets: set[str] = set()
    for position, entry in enumerate(raw_fleets, start=1):
        if not isinstance(entry, dict):
            raise InventoryError(f"fleet {position} must be a JSON object")
        fleet = _fleet(entry, position, seen_targets)
        if fleet.name in seen_fleets:
            raise InventoryError(f"fleet {fleet.name} appears twice")
        seen_fleets.add(fleet.name)
        fleets.append(fleet)

    return Inventory(tuple(targets), tuple(runbooks), tuple(fleets))
