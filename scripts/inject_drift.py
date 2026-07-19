#!/usr/bin/env python
"""Inject controlled, replayable data drift into a **lab** NetBox instance.

This is test/demo tooling, deliberately kept **outside** ``src/sot_guard`` : the SoT Guard
engine is strictly read-only, this script is the only thing in the repo that writes to NetBox.
It exists so an audit has something real to detect, and so integration tests have a fixture.

Three commands tell the whole story::

    seed     make the dataset conform to rules/netbox-demo-convention.yaml  -> score ~100
    inject   introduce known defects                                        -> score drops
    revert   restore every change recorded in the state file                -> score ~100

Every mutation is recorded in a JSON state file so ``revert`` is exact, and selection is
seeded so two runs produce identical drift.

    python scripts/inject_drift.py seed   --url ... --token ...
    python scripts/inject_drift.py inject --url ... --token ...
    python scripts/inject_drift.py revert --url ... --token ...

**Never point this at production.** It requires a write-enabled token and mutates objects.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

import pynetbox
import typer
from rich.console import Console

app = typer.Typer(
    help="Inject controlled, replayable drift into a lab NetBox (writes!).",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()

DEFAULT_STATE = Path(__file__).with_name(".drift-state.json")
#: Structural scope, mirroring rules/netbox-demo-convention.yaml. Deliberately NOT filtered on
#: `name`: a device renamed off-convention must stay in scope, or drift becomes invisible.
DEVICE_FILTER = {"site_group": "branch-offices", "role__n": "patch-panel"}


# --------------------------------------------------------------------------- state


def _load_state(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    changes: list[dict[str, Any]] = data.get("changes", [])
    return changes


def _save_state(path: Path, changes: list[dict[str, Any]]) -> None:
    path.write_text(json.dumps({"changes": changes}, indent=2), encoding="utf-8")


def _record(
    changes: list[dict[str, Any]], endpoint: str, obj_id: int, field: str, old: Any, new: Any
) -> None:
    changes.append(
        {"op": "update", "endpoint": endpoint, "id": obj_id, "field": field, "old": old, "new": new}
    )


# --------------------------------------------------------------------------- helpers


def _api(url: str, token: str) -> Any:
    return pynetbox.api(url, token=token)


def _devices(nb: Any) -> list[Any]:
    """In-scope devices, deterministically ordered."""
    return sorted(nb.dcim.devices.filter(**DEVICE_FILTER), key=lambda d: d.id)


def _apply(obj: Any, field: str, value: Any, dry_run: bool) -> None:
    if dry_run:
        return
    setattr(obj, field, value)
    obj.save()


# --------------------------------------------------------------------------- commands


@app.command()
def seed(
    url: str = typer.Option(..., "--url", envvar="NETBOX_URL"),
    token: str = typer.Option(..., "--token", envvar="NETBOX_TOKEN"),
    state: Path = typer.Option(DEFAULT_STATE, "--state"),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Make the dataset conform: populate the serial numbers the demo data lacks."""
    nb = _api(url, token)
    changes = _load_state(state)
    touched = 0
    for device in _devices(nb):
        if not device.serial:
            new = f"SN-{device.id:05d}"
            _record(changes, "dcim.devices", device.id, "serial", device.serial, new)
            _apply(device, "serial", new, dry_run)
            touched += 1
    if not dry_run:
        _save_state(state, changes)
    console.print(f"[green]seed[/]: {touched} serial(s) populated{' (dry-run)' if dry_run else ''}")


@app.command()
def inject(
    url: str = typer.Option(..., "--url", envvar="NETBOX_URL"),
    token: str = typer.Option(..., "--token", envvar="NETBOX_TOKEN"),
    state: Path = typer.Option(DEFAULT_STATE, "--state"),
    seed_value: int = typer.Option(42, "--seed", help="Makes the drift reproducible."),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Introduce known defects: off-convention name, wrong site, duplicate IP, blank serial."""
    nb = _api(url, token)
    changes = _load_state(state)
    rng = random.Random(seed_value)
    devices = _devices(nb)
    if len(devices) < 4:
        raise typer.Exit(code=1)
    picks = rng.sample(devices, 4)
    summary: list[str] = []

    # 1. FORMAT_MISMATCH - a name that breaks the convention outright.
    d0 = picks[0]
    old_name = str(d0.name)
    new_name = f"BADNAME{d0.id}"
    _record(changes, "dcim.devices", d0.id, "name", old_name, new_name)
    _apply(d0, "name", new_name, dry_run)
    summary.append(f"FORMAT_MISMATCH       {old_name} -> {new_name}")

    # 2. ATTRIBUTE_INCOHERENCE - valid format, but the city no longer matches the site.
    d1 = picks[1]
    old_d1 = str(d1.name)
    parts = old_d1.split("-")
    if len(parts) >= 3:
        drifted = "-".join([parts[0], "elsewhere", *parts[2:]])
        _record(changes, "dcim.devices", d1.id, "name", old_d1, drifted)
        _apply(d1, "name", drifted, dry_run)
        summary.append(f"ATTRIBUTE_INCOHERENCE {old_d1} -> {drifted}")

    # 3. MISSING_FIELD - wipe a serial that `seed` populated.
    d2 = picks[2]
    if d2.serial:
        _record(changes, "dcim.devices", d2.id, "serial", d2.serial, "")
        _apply(d2, "serial", "", dry_run)
        summary.append(f"MISSING_FIELD         {d2.name} serial cleared")

    # 4. DUPLICATE_VALUE - clone an existing IP address.
    existing = next(iter(nb.ipam.ip_addresses.filter(limit=1)), None)
    if existing is not None:
        if dry_run:
            summary.append(f"DUPLICATE_VALUE      would duplicate {existing.address}")
        else:
            created = nb.ipam.ip_addresses.create(
                address=str(existing.address), description="sot-guard drift duplicate"
            )
            changes.append({"op": "create", "endpoint": "ipam.ip_addresses", "id": created.id})
            summary.append(f"DUPLICATE_VALUE      {existing.address} duplicated")

    if not dry_run:
        _save_state(state, changes)
    console.print(f"[yellow]inject[/] (seed={seed_value}){' (dry-run)' if dry_run else ''}:")
    for line in summary:
        console.print(f"  {line}")


@app.command()
def revert(
    url: str = typer.Option(..., "--url", envvar="NETBOX_URL"),
    token: str = typer.Option(..., "--token", envvar="NETBOX_TOKEN"),
    state: Path = typer.Option(DEFAULT_STATE, "--state"),
) -> None:
    """Undo every recorded change, newest first, then clear the state file."""
    nb = _api(url, token)
    changes = _load_state(state)
    if not changes:
        console.print("[dim]nothing to revert[/]")
        return
    undone = 0
    for change in reversed(changes):
        app_name, endpoint_name = str(change["endpoint"]).split(".")
        endpoint = getattr(getattr(nb, app_name), endpoint_name)
        obj = endpoint.get(change["id"])
        if obj is None:
            continue
        if change["op"] == "create":
            obj.delete()
        else:
            setattr(obj, str(change["field"]), change["old"])
            obj.save()
        undone += 1
    state.unlink(missing_ok=True)
    console.print(f"[green]revert[/]: {undone} change(s) undone, state cleared")


if __name__ == "__main__":
    app()
