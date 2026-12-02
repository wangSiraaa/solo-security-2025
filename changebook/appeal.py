"""Drive one appeal workbench end to end.

A case file names the reservations under review, the facts each seat may see,
the practice slots the relief office holds, and an ordered list of operations.
The same workbench is used for the school's and the pupil's queries so the
result each side can read comes from one record.
"""

from datetime import date

from . import regime
from .evidence import EvidenceDesk, purge_expired
from .register import Register
from .relief import PracticeSlot, ReliefOffice


def _date(value) -> date:
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


class Workbench:
    def __init__(self, register: Register, case: dict) -> None:
        self.register = register
        self.facts = case.get('facts', {})
        self.relief = ReliefOffice(slots={
            record['slot']: PracticeSlot(
                record['slot'], record['cabinet'], record['category'], record.get('available', True)
            )
            for record in case.get('slots', [])
        })
        self.evidence = EvidenceDesk()
        self.results: dict[str, dict] = {}
        self.log: list[dict] = []

    def _record(self, reservation: str, event: str, **detail) -> None:
        self.log.append({'reservation': reservation, 'event': event, **detail})

    def run(self, operations: list[dict]) -> 'Workbench':
        for op in operations:
            getattr(self, '_' + op['op'])(op)
        return self

    # -- claim / return ----------------------------------------------------

    def _claim(self, op: dict) -> None:
        self._record(op['reservation'], 'claim', accepted=True)

    def _return(self, op: dict) -> None:
        self._record(op['reservation'], 'return', return_slip=op.get('return_slip'))

    # -- adjudication -----------------------------------------------------

    def _claimed_and_returned(self, reservation: str) -> bool:
        events = {(entry['reservation'], entry['event']) for entry in self.log}
        return (reservation, 'claim') in events and (reservation, 'return') in events

    def _adjudicate(self, op: dict) -> None:
        reservation = op['reservation']
        if not self._claimed_and_returned(reservation):
            self.results.setdefault(reservation, {})['adjudication'] = 'refused: no claim and return on record'
            self._record(reservation, 'adjudication_refused', reason='claim_return_required')
            return
        facts = self.facts[reservation]
        result = regime.adjudicate(facts)
        self.results.setdefault(reservation, {})['adjudication'] = result
        self._record(reservation, 'adjudicated', verdict=result['verdict'])

    # -- relief -----------------------------------------------------------

    def _relief(self, op: dict) -> None:
        reservation = op['reservation']
        if not self._claimed_and_returned(reservation):
            self.results.setdefault(reservation, {})['relief'] = 'refused: claim_return_required'
            self._record(reservation, 'relief_unavailable', reason='claim_return_required')
            return
        facts = self.facts[reservation]
        verdict = regime.adjudicate(facts)['verdict']
        if verdict['kind'] != 'causation':
            self._record(reservation, 'relief_unavailable', verdict=verdict)
            self.results.setdefault(reservation, {})['relief'] = 'no_causation'
            return
        cabinet = op.get('cabinet') or self.register.for_reservation(reservation).stage
        self.relief.record_finding(reservation, op['pupil'], op['category'], cabinet, verdict)
        as_of = _date(op.get('as_of', date.today()))
        if op.get('withhold'):
            case = self.relief.withhold(reservation, op['withhold'])
        else:
            case = self.relief.book(reservation, as_of)
        self.results.setdefault(reservation, {})['relief'] = case.state
        self._record(reservation, 'relief', state=case.state)

    def _check_in(self, op: dict) -> None:
        reservation = op['reservation']
        as_of = _date(op.get('as_of', date.today()))
        try:
            outcome = self.relief.check_in(reservation, op['stage'], as_of, op['cabinet'])
        except ValueError as error:
            self.results.setdefault(reservation, {})['check_in'] = f'refused: {error}'
            self._record(reservation, 'check_in_refused', reason=str(error))
            return
        self.results.setdefault(reservation, {})['check_in'] = 'opened'
        self._record(reservation, 'check_in', appointment=outcome['appointment'], cabinet=outcome['cabinet'])

    def _convert(self, op: dict) -> None:
        case = self.relief.convert(op['reservation'], op['new_reservation'], op['slot'])
        self.results.setdefault(op['reservation'], {})['relief'] = case.state
        self._record(op['reservation'], 'converted', appointment=case.appointment)

    # -- evidence ---------------------------------------------------------

    def _witness_seat(self, op: dict) -> None:
        seal = self.evidence.seat_witness(
            op['reservation'], op['regime'], op['result'], _date(op['as_of'])
        )
        self._record(op['reservation'], 'witness_seated', sealed=seal is not None)

    def _witness_replay(self, op: dict) -> None:
        try:
            self.evidence.replay_through_witness(op['reservation'], op['exemption'])
        except Exception as error:
            self._record(op['reservation'], 'witness_replay_refused', reason=str(error))

    def _custody(self, op: dict) -> None:
        try:
            self.evidence.place_in_custody(
                op['reservation'], op.get('substance', {}), _date(op['checked_in_on']),
                op['keep_days'], op.get('authorized', False),
            )
        except Exception as error:
            self._record(op['reservation'], 'custody_refused', reason=str(error))

    def _reverify(self, op: dict) -> None:
        try:
            result = self.evidence.reverify_in_custody(
                op['reservation'], _date(op['as_of']), op.get('exception')
            )
            self.results.setdefault(op['reservation'], {})['reverify'] = result
            self._record(op['reservation'], 'reverified', exception=result['exception'])
        except Exception as error:
            self.results.setdefault(op['reservation'], {})['reverify'] = f'refused: {error}'
            self._record(op['reservation'], 'reverify_refused', reason=str(error))

    def _delete(self, op: dict) -> None:
        result = self.evidence.delete_before_leaving(
            op['reservation'], _date(op['as_of']), op['attachment']
        )
        self.results.setdefault(op['reservation'], {})['deleted'] = result
        self._record(op['reservation'], 'attachment_deleted', attachment=op['attachment'])

    def _purge(self, op: dict) -> None:
        purged = purge_expired(self.evidence, _date(op['as_of']))
        self._record('*', 'purged', reservations=purged)

    # -- queries ----------------------------------------------------------

    def school_view(self) -> dict:
        return {
            'reservations': {
                reservation: {
                    'adjudication': self.results.get(reservation, {}).get('adjudication'),
                    'relief': self.relief.view(reservation),
                    'check_in': self.results.get(reservation, {}).get('check_in'),
                }
                for reservation in self.facts
            },
            'refusals': self.evidence.refusals,
            'deletions': self.evidence.deletions,
            'log': self.log,
        }

    def pupil_view(self) -> dict:
        return {
            'reservations': {
                reservation: {
                    'relief': self.relief.view(reservation),
                    'check_in': self.results.get(reservation, {}).get('check_in'),
                }
                for reservation in self.facts
            },
            'log': [entry for entry in self.log if entry.get('event') in (
                'booked', 'checked_in', 'converted', 'owed', 'relief', 'check_in'
            )],
        }
