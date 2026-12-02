"""Extend the site register with what was actually used for one reservation.

The catalogue keeps defaults and per-stage overrides.  This register also
stores, per reservation, the site override really in force, the segment number
bound at that moment, and the return slip the counter actually handed back.
Values are validated against the catalogue's setting definitions.
"""

from dataclasses import dataclass
from pathlib import Path
import json

from .catalog import Catalog, current, load as load_catalog


@dataclass(frozen=True)
class SiteRecord:
    reservation: str
    stage: str
    overrides: dict[str, object]
    applied: dict[str, object]
    segment: str
    return_slip: dict | None


@dataclass(frozen=True)
class Register:
    catalog: Catalog
    records: dict[str, SiteRecord]

    def for_reservation(self, reservation: str) -> SiteRecord:
        if reservation not in self.records:
            raise KeyError(f'unknown reservation: {reservation}')
        return self.records[reservation]


def _applied_overrides(catalog: Catalog, stage: str, extra: dict[str, object]) -> dict[str, object]:
    defaults = {name: setting.default for name, setting in catalog.settings.items()}
    applied = current(catalog, stage) | extra
    return {name: value for name, value in applied.items() if value != defaults[name]}


def load(path: Path) -> Register:
    catalog = load_catalog(path)
    data = json.loads(path.read_text(encoding='utf-8'))
    records = {}
    for reservation, record in data.get('records', {}).items():
        stage = record['stage']
        if stage not in catalog.stages:
            raise ValueError(f'unknown stage: {stage}')
        extra = {
            name: catalog.settings[name].check(value)
            for name, value in record.get('override', {}).items()
        }
        applied = current(catalog, stage) | extra
        overrides = _applied_overrides(catalog, stage, extra)
        records[reservation] = SiteRecord(
            reservation=reservation,
            stage=stage,
            overrides=overrides,
            applied=applied,
            segment=record['segment'],
            return_slip=record.get('return_slip'),
        )
    return Register(catalog, records)
