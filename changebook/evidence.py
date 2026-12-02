"""Witness seating and time-limited evidence custody.

The school cannot keep two appeal systems, so this module is guarded by two
hard rules:

* There is a single witness seat, occupied at one claim instant for one
  reservation.  Its sealed result may only replay the regime it saw.  An
  exemption that appears later, seen by neither side, cannot be re-performed
  by the witness.
* Custody is the other method: a pupil may voluntarily escrow a review
  material for the whole reservation without taking the single witness seat.
  Custody stores a copy for a bounded period and must destroy it at expiry.
  Returns that never granted custody keep no secret attachment.

Refusals are raised as ``PrivacyError`` and carry no retained payload.
"""

from dataclasses import dataclass, field, replace
from datetime import date, timedelta


class PrivacyError(Exception):
    """Raised when an operation would retain or replay evidence unlawfully."""


@dataclass(frozen=True)
class Seal:
    seat: str
    regime: str
    result: dict
    sealed_on: date


@dataclass(frozen=True)
class Escrow:
    checked_in_on: date
    expiry: date
    substance: dict
    destroyed: bool = False
    destroyed_on: date | None = None


@dataclass
class EvidenceDesk:
    seat: Seal | None = None
    escrows: dict[str, Escrow] = field(default_factory=dict)
    deletions: list[dict] = field(default_factory=list)
    refusals: list[dict] = field(default_factory=list)

    def in_witness_seat(self, reservation: str) -> bool:
        return self.seat is not None and self.seat.seat == reservation

    def seat_witness(self, reservation: str, regime: str, result: dict, as_of: date) -> Seal | None:
        """Seat the single witness at the claim instant and seal its own result.

        The seat is occupied by at most one reservation.  A busy seat cannot
        witness another return and no duplicate seat is opened; returns
        ``None`` when the seat is already taken.
        """
        if self.seat is not None:
            return None
        seal = Seal(seat=reservation, regime=regime, result=result, sealed_on=as_of)
        self.seat = seal
        return seal

    def replay_through_witness(self, reservation: str, new_exemption: str) -> dict:
        """Ask the sealed witness to fold in an exemption it never saw."""
        if not self.in_witness_seat(reservation):
            raise PrivacyError('this reservation did not take the witness seat')
        self.refusals.append({
            'reservation': reservation,
            'action': 'witness_replay',
            'reason': 'exemption_unseen_by_witness',
            'exemption': new_exemption,
        })
        raise PrivacyError('witness cannot replay an exemption unseen when sealed')

    def place_in_custody(self, reservation: str, substance: dict, checked_in_on: date, keep_days: int, authorized: bool) -> Escrow:
        """Hold a copy for ``keep_days`` when the return granted custody.

        Custody is the alternative to the witness seat: a return that already
        holds the single seat cannot also escrow a review material.
        """
        if self.in_witness_seat(reservation):
            self.refusals.append({
                'reservation': reservation,
                'action': 'custody',
                'reason': 'witness_seat_held',
            })
            raise PrivacyError('a return holding the witness seat cannot also escrow')
        if not authorized:
            self.refusals.append({
                'reservation': reservation,
                'action': 'custody',
                'reason': 'no_custody_authorization',
            })
            raise PrivacyError('return did not authorize custody of the attachment')
        if keep_days <= 0:
            raise PrivacyError('custody period must be positive')
        escrow = Escrow(
            checked_in_on=checked_in_on,
            expiry=checked_in_on + timedelta(days=keep_days),
            substance=dict(substance),
        )
        self.escrows[reservation] = escrow
        return escrow

    def reverify_in_custody(self, reservation: str, as_of: date, exception: str | None) -> dict:
        """Re-check within the period using an exception approved on appeal day."""
        escrow = self.escrows.get(reservation)
        if escrow is None:
            raise PrivacyError('no custody record for this reservation')
        if escrow.destroyed:
            raise PrivacyError('custody evidence has already been destroyed')
        if as_of > escrow.expiry:
            raise PrivacyError('custody period has expired')
        if exception is None:
            raise PrivacyError('no approved exception to apply')
        return {'reservation': reservation, 'exception': exception, 'as_of': as_of}

    def expire(self, reservation: str, as_of: date) -> bool:
        """Destroy a custody copy when its promised period ends."""
        escrow = self.escrows.get(reservation)
        if escrow is None or escrow.destroyed:
            return False
        if as_of < escrow.expiry:
            return False
        self.escrows[reservation] = replace(escrow, substance={}, destroyed=True, destroyed_on=as_of)
        return True

    def delete_before_leaving(self, reservation: str, as_of: date, attachment: str) -> dict:
        """Delete an identity attachment before the pupil leaves the cabinet.

        Nothing is retained.  The counter's return slip lives in the site
        register, not here, so an appeal can still rely on the original slip.
        """
        self.deletions.append({
            'reservation': reservation,
            'attachment': attachment,
            'deleted_on': str(as_of),
        })
        return {'reservation': reservation, 'attachment': attachment, 'retained': False}


def purge_expired(desk: EvidenceDesk, as_of: date) -> list[str]:
    """Destroy every escrow whose deadline has passed."""
    purged = []
    for reservation in list(desk.escrows):
        if desk.expire(reservation, as_of):
            purged.append(reservation)
    return purged
