"""Relief office: unconverted reservations, practice slots and a single credit.

Relief only acts on rights the adjudication seat actually found affected.
It opens one practice appointment for the pupil that the cabinet will let
through once, or records an owed bond when it cannot.  Every step leaves an
audit trail readable by both the school and the pupil.
"""

from dataclasses import dataclass, field
from datetime import date

RELIEF_STATES = ('owed', 'appointed', 'checked_in', 'converted')


@dataclass(frozen=True)
class PracticeSlot:
    slot: str
    cabinet: str
    category: str
    available: bool = True


@dataclass
class ReliefCase:
    reservation: str
    pupil: str
    category: str
    cabinet: str
    state: str
    appointment: str | None = None
    slot: str | None = None
    token: str | None = None
    token_open: bool = False
    checked_in_at: date | None = None


@dataclass
class ReliefOffice:
    slots: dict[str, PracticeSlot] = field(default_factory=dict)
    credit: dict[str, ReliefCase] = field(default_factory=dict)
    audit: list[dict] = field(default_factory=list)

    def _log(self, reservation: str, side: str, event: str, **detail) -> None:
        self.audit.append({
            'reservation': reservation,
            'side': side,
            'event': event,
            **detail,
        })

    def _slot_for(self, category: str, cabinet: str) -> PracticeSlot | None:
        for slot in self.slots.values():
            if slot.category == category and slot.cabinet == cabinet and slot.available:
                return slot
        return None

    def _occupy(self, slot: PracticeSlot) -> None:
        self.slots[slot.slot] = PracticeSlot(slot.slot, slot.cabinet, slot.category, available=False)

    def _reopen(self, slot_name: str) -> None:
        slot = self.slots[slot_name]
        self.slots[slot_name] = PracticeSlot(slot.slot, slot.cabinet, slot.category, available=True)

    def record_finding(self, reservation: str, pupil: str, category: str, cabinet: str, verdict: dict) -> ReliefCase:
        """Open a relief case only for a genuinely affected right."""
        if verdict.get('kind') != 'causation' or verdict.get('reason') != 'new_config_block':
            raise ValueError('relief requires an adjudicated causation finding')
        case = ReliefCase(reservation, pupil, category, cabinet, 'owed')
        self.credit[reservation] = case
        self._log(reservation, 'school', 'finding_recorded', verdict='causation')
        return case

    def book(self, reservation: str, as_of: date) -> ReliefCase:
        """Turn the single credit into a one-open practice appointment."""
        case = self.credit[reservation]
        if case.state != 'owed':
            raise ValueError('credit is not owed or already booked')
        slot = self._slot_for(case.category, case.cabinet)
        if slot is None:
            self._log(reservation, 'school', 'owed', reason='no_practice_slot')
            self._log(reservation, 'pupil', 'owed', reason='no_practice_slot')
            return case
        self._occupy(slot)
        case.state = 'appointed'
        case.appointment = f'practice-{reservation}'
        case.slot = slot.slot
        case.token = f'practice-token-{reservation}'
        case.token_open = True
        self._log(reservation, 'school', 'booked', appointment=case.appointment, slot=slot.slot, cabinet=slot.cabinet)
        self._log(reservation, 'pupil', 'booked', appointment=case.appointment, slot=slot.slot, cabinet=slot.cabinet)
        return case

    def withhold(self, reservation: str, reason: str) -> ReliefCase:
        """Record that relief is owed but cannot be provided."""
        case = self.credit[reservation]
        case.state = 'owed'
        self._log(reservation, 'school', 'owed', reason=reason)
        self._log(reservation, 'pupil', 'owed', reason=reason)
        return case

    def check_in(self, reservation: str, stage: str, as_of: date, cabinet: str) -> dict:
        """Let the cabinet open exactly once for the appointed slot."""
        case = self.credit.get(reservation)
        if case is None:
            raise ValueError('no relief case for this reservation')
        if case.state != 'appointed' or case.slot is None:
            raise ValueError('no open practice appointment')
        if not case.token_open:
            raise ValueError('practice token already used')
        slot = self.slots[case.slot]
        if stage != slot.cabinet or cabinet != slot.cabinet or cabinet != case.cabinet:
            raise ValueError('cabinet does not match the appointed practice slot')
        case.token_open = False
        case.state = 'checked_in'
        case.checked_in_at = as_of
        self._log(reservation, 'school', 'checked_in', slot=case.slot, cabinet=cabinet)
        self._log(reservation, 'pupil', 'checked_in', slot=case.slot, cabinet=cabinet)
        return {'reservation': reservation, 'appointment': case.appointment, 'cabinet': cabinet, 'checked_in_on': str(as_of)}

    def convert(self, reservation: str, new_reservation: str, slot: str) -> ReliefCase:
        """Convert the original reservation into the practice appointment."""
        case = self.credit[reservation]
        if case.state not in ('appointed', 'owed'):
            raise ValueError('credit cannot be converted in this state')
        if case.state == 'appointed' and case.slot is not None:
            self._reopen(case.slot)
        case.appointment = new_reservation
        case.slot = slot
        case.state = 'converted'
        self._log(reservation, 'school', 'converted', appointment=new_reservation, slot=slot)
        self._log(reservation, 'pupil', 'converted', appointment=new_reservation, slot=slot)
        return case

    def view(self, reservation: str) -> dict:
        """Read-only result visible to both the school and the pupil."""
        case = self.credit.get(reservation)
        if case is None:
            return {'reservation': reservation, 'state': None}
        return {
            'reservation': reservation,
            'pupil': case.pupil,
            'category': case.category,
            'cabinet': case.cabinet,
            'state': case.state,
            'appointment': case.appointment,
            'slot': case.slot,
            'token_open': case.token_open,
            'checked_in_on': str(case.checked_in_at) if case.checked_in_at else None,
        }
