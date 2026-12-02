"""Run the same seen facts through the contracted and practical rule sets.

The school keeps exactly one long-term appeal system.  Both rule sets are
implemented here as two independent audits over the *same* record: the old
contracted terms (``legacy``) and the practical rules (``practical``).  A
causation verdict needs both to agree that the pupil was entitled, that the
item was actually in the cabinet, and that the only change was the new
configuration blocking the claim.
"""

REGIMES = ('legacy', 'practical')
ELIGIBILITY_SOURCES = ('at_claim', 'backfilled', 'category_never')
RETURN_REASONS = ('new_config_block', 'cabinet_lock_fault', 'empty', 'other')


def _eligible(facts: dict) -> bool:
    """Was borrowing entitlement genuinely held for this category?

    Entitlement may come from what was held at the claim or from an exemption
    that was already part of the original reservation and has since been
    confirmed.  A category that never allowed the item and entitlement
    back-filled by the counter after the return can never be backdated.
    """
    source = facts.get('eligibility_source', 'at_claim')
    if source in ('backfilled', 'category_never'):
        return False
    if facts.get('claim_eligibility'):
        return True
    included = facts.get('included_exemption')
    return bool(
        included
        and included.get('part_of_reservation')
        and included.get('confirmed_at')
    )


def _applied_exemptions(facts: dict) -> list[str]:
    """Exemptions a regime may actually rely on.

    Anything the two sides saw at claim or that was part of the original
    reservation is fair game.  An exemption appended after the fact was seen
    by neither side and is never replayable.
    """
    applied = []
    included = facts.get('included_exemption')
    if included and included.get('part_of_reservation') and included.get('confirmed_at'):
        applied.append(included.get('name', 'included'))
    return applied


def evaluate(facts: dict, regime: str) -> dict:
    if regime not in REGIMES:
        raise ValueError(f'unknown regime: {regime}')
    return {
        'regime': regime,
        'eligible': _eligible(facts),
        'item_present': bool(facts.get('item_present')),
        'blocked_by_new_config': facts.get('return_reason') == 'new_config_block',
        'applied_exemptions': _applied_exemptions(facts),
        'ignored_exemptions': list(facts.get('exemptions_added_later') or []),
    }


def adjudicate(facts: dict) -> dict:
    """Return both regime outcomes and the joint causation verdict."""
    legacy = evaluate(facts, 'legacy')
    practical = evaluate(facts, 'practical')
    both_eligible = legacy['eligible'] and practical['eligible']
    both_present = legacy['item_present'] and practical['item_present']
    reason = facts.get('return_reason')

    if not both_eligible:
        verdict = {'kind': 'no_causation', 'reason': 'no_eligibility'}
    elif not both_present:
        verdict = {'kind': 'no_causation', 'reason': 'cabinet_empty'}
    elif reason == 'cabinet_lock_fault':
        verdict = {'kind': 'no_causation', 'reason': 'lock_fault'}
    elif reason != 'new_config_block':
        verdict = {'kind': 'no_causation', 'reason': 'not_new_config'}
    else:
        verdict = {'kind': 'causation', 'reason': 'new_config_block'}

    return {'legacy': legacy, 'practical': practical, 'verdict': verdict}
