"""Tests for the appeal, relief, and evidence rules."""

import unittest
from datetime import date

from changebook import regime
from changebook.appeal import Workbench
from changebook.catalog import Catalog, Setting
from changebook.evidence import EvidenceDesk, PrivacyError
from changebook.register import Register, SiteRecord
from changebook.relief import PracticeSlot, ReliefOffice


def _register() -> Register:
    settings = {
        'borrow_category': Setting('practice', 'text', 'synthetic'),
    }
    catalog = Catalog('t-1', settings, {'practice': {}, 'other': {}})
    record = SiteRecord(
        reservation='R-1',
        stage='practice',
        overrides={},
        applied={'borrow_category': 'synthetic'},
        segment='SEG-1',
        return_slip={'reason': 'new_config_block', 'returned': True},
    )
    return Register(catalog, {'R-1': record})


BASE = {
    'claim_eligibility': True,
    'item_present': True,
    'return_reason': 'new_config_block',
    'segment': 'SEG-1',
    'eligibility_source': 'at_claim',
}


class AdjudicationTests(unittest.TestCase):
    def test_clean_causation(self):
        result = regime.adjudicate(BASE)
        self.assertEqual(result['verdict'], {'kind': 'causation', 'reason': 'new_config_block'})

    def test_category_never_eligible_withdraws_attribution(self):
        facts = {**BASE, 'eligibility_source': 'category_never', 'claim_eligibility': False}
        result = regime.adjudicate(facts)
        self.assertEqual(result['verdict']['kind'], 'no_causation')
        self.assertEqual(result['verdict']['reason'], 'no_eligibility')

    def test_empty_cabinet_withdraws_attribution(self):
        facts = {**BASE, 'item_present': False}
        result = regime.adjudicate(facts)
        self.assertEqual(result['verdict']['reason'], 'cabinet_empty')

    def test_lock_fault_is_no_causation(self):
        facts = {**BASE, 'return_reason': 'cabinet_lock_fault'}
        result = regime.adjudicate(facts)
        self.assertEqual(result['verdict']['reason'], 'lock_fault')

    def test_backfilled_eligibility_cannot_count(self):
        facts = {**BASE, 'eligibility_source': 'backfilled'}
        self.assertEqual(regime.adjudicate(facts)['verdict']['kind'], 'no_causation')

    def test_included_exemption_confirmed_later_counts(self):
        facts = {
            'claim_eligibility': False,
            'item_present': True,
            'return_reason': 'new_config_block',
            'included_exemption': {
                'name': 'DE-1',
                'part_of_reservation': True,
                'confirmed_at': '2026-12-01',
            },
        }
        result = regime.adjudicate(facts)
        self.assertEqual(result['verdict']['kind'], 'causation')
        self.assertEqual(result['legacy']['applied_exemptions'], ['DE-1'])

    def test_unseen_later_exemption_is_ignored(self):
        facts = {
            **BASE,
            'claim_eligibility': False,
            'exemptions_added_later': ['DE-2'],
        }
        result = regime.adjudicate(facts)
        self.assertEqual(result['legacy']['ignored_exemptions'], ['DE-2'])
        self.assertEqual(result['legacy']['eligible'], False)


class ReliefTests(unittest.TestCase):
    def _office(self) -> ReliefOffice:
        return ReliefOffice(slots={
            'P-1': PracticeSlot('P-1', 'practice', 'synthetic'),
            'P-2': PracticeSlot('P-2', 'other', 'synthetic'),
        })

    def test_clean_case_books_and_checks_in(self):
        office = self._office()
        office.record_finding('R-1', 'S-1', 'synthetic', 'practice', {'kind': 'causation', 'reason': 'new_config_block'})
        office.book('R-1', date(2026, 12, 2))
        out = office.check_in('R-1', 'practice', date(2026, 12, 2), 'practice')
        self.assertEqual(out['cabinet'], 'practice')
        with self.assertRaises(ValueError):
            office.check_in('R-1', 'practice', date(2026, 12, 3), 'practice')

    def test_missing_slot_owes_relief(self):
        office = ReliefOffice(slots={})
        office.record_finding('R-1', 'S-1', 'synthetic', 'practice', {'kind': 'causation', 'reason': 'new_config_block'})
        case = office.book('R-1', date(2026, 12, 2))
        self.assertEqual(case.state, 'owed')

    def test_withheld_case_cannot_check_in_other_cabinet(self):
        office = self._office()
        office.record_finding('R-1', 'S-1', 'synthetic', 'practice', {'kind': 'causation', 'reason': 'new_config_block'})
        office.withhold('R-1', 'slot_given_to_other_case')
        with self.assertRaises(ValueError):
            office.check_in('R-1', 'other', date(2026, 12, 2), 'other')

    def test_last_suitable_slot_to_another_case_owes_and_other_cabinet_stays_shut(self):
        office = ReliefOffice(slots={
            'P-1': PracticeSlot('P-1', 'practice', 'synthetic', available=False),
            'P-2': PracticeSlot('P-2', 'other', 'synthetic', available=True),
        })
        office.record_finding('R-1', 'S-1', 'synthetic', 'practice', {'kind': 'causation', 'reason': 'new_config_block'})
        case = office.book('R-1', date(2026, 12, 2))
        self.assertEqual(case.state, 'owed')
        self.assertFalse(case.token_open)
        with self.assertRaises(ValueError):
            office.check_in('R-1', 'other', date(2026, 12, 2), 'other')

    def test_no_causation_cannot_open_relief(self):
        office = self._office()
        with self.assertRaises(ValueError):
            office.record_finding('R-1', 'S-1', 'synthetic', 'practice', {'kind': 'no_causation', 'reason': 'cabinet_empty'})


class EvidenceTests(unittest.TestCase):
    def test_witness_refuses_unseen_exemption(self):
        desk = EvidenceDesk()
        desk.seat_witness('R-1', 'legacy', {'result': 'ok'}, date(2026, 12, 2))
        with self.assertRaises(PrivacyError):
            desk.replay_through_witness('R-1', 'DE-late')
        self.assertEqual(desk.refusals[-1]['reason'], 'exemption_unseen_by_witness')

    def test_busy_seat_is_not_doubled(self):
        desk = EvidenceDesk()
        first = desk.seat_witness('R-1', 'legacy', {'result': 'ok'}, date(2026, 12, 2))
        self.assertIsNotNone(first)
        self.assertIsNone(desk.seat_witness('R-2', 'practical', {'result': 'ok'}, date(2026, 12, 2)))
        self.assertFalse(desk.in_witness_seat('R-2'))

    def test_seat_holder_cannot_also_escrow(self):
        desk = EvidenceDesk()
        desk.seat_witness('R-1', 'legacy', {'result': 'ok'}, date(2026, 12, 2))
        with self.assertRaises(PrivacyError):
            desk.place_in_custody('R-1', {'secret': 'a'}, date(2026, 12, 2), 5, authorized=True)
        self.assertEqual(desk.refusals[-1]['reason'], 'witness_seat_held')

    def test_custody_requires_authorization(self):
        desk = EvidenceDesk()
        with self.assertRaises(PrivacyError):
            desk.place_in_custody('R-2', {'secret': 'a'}, date(2026, 12, 2), 5, authorized=False)
        self.assertEqual(desk.refusals[-1]['reason'], 'no_custody_authorization')

    def test_custody_is_destroyed_at_expiry(self):
        desk = EvidenceDesk()
        desk.place_in_custody('R-3', {'secret': 'a'}, date(2026, 12, 2), 5, authorized=True)
        self.assertEqual(desk.reverify_in_custody('R-3', date(2026, 12, 6), 'EX-1')['exception'], 'EX-1')
        self.assertTrue(desk.expire('R-3', date(2026, 12, 7)))
        self.assertEqual(desk.escrows['R-3'].substance, {})
        with self.assertRaises(PrivacyError):
            desk.reverify_in_custody('R-3', date(2026, 12, 7), 'EX-1')

    def test_reverify_after_period_is_refused(self):
        desk = EvidenceDesk()
        desk.place_in_custody('R-4', {'secret': 'a'}, date(2026, 12, 2), 5, authorized=True)
        with self.assertRaises(PrivacyError):
            desk.reverify_in_custody('R-4', date(2026, 12, 8), 'EX-1')

    def test_reverify_without_exception_is_refused(self):
        desk = EvidenceDesk()
        desk.place_in_custody('R-5', {'secret': 'a'}, date(2026, 12, 2), 5, authorized=True)
        with self.assertRaises(PrivacyError):
            desk.reverify_in_custody('R-5', date(2026, 12, 3), None)

    def test_delete_before_leaving_retains_nothing(self):
        desk = EvidenceDesk()
        result = desk.delete_before_leaving('R-6', date(2026, 12, 2), 'id-attachment')
        self.assertFalse(result['retained'])
        self.assertNotIn('R-6', desk.escrows)
        self.assertEqual(desk.deletions[-1]['attachment'], 'id-attachment')


class WorkbenchTests(unittest.TestCase):
    def test_end_to_end_clean_case(self):
        case = {
            'facts': {k: dict(v) for k, v in {'R-1': BASE}.items()},
            'slots': [{'slot': 'P-1', 'cabinet': 'practice', 'category': 'synthetic'}],
            'operations': [
                {'op': 'claim', 'reservation': 'R-1'},
                {'op': 'return', 'reservation': 'R-1'},
                {'op': 'adjudicate', 'reservation': 'R-1'},
                {'op': 'relief', 'reservation': 'R-1', 'pupil': 'S-1', 'category': 'synthetic', 'as_of': '2026-12-02'},
                {'op': 'check_in', 'reservation': 'R-1', 'stage': 'practice', 'cabinet': 'practice', 'as_of': '2026-12-02'},
            ],
        }
        bench = Workbench(_register(), case).run(case['operations'])
        self.assertEqual(bench.results['R-1']['check_in'], 'opened')
        self.assertEqual(bench.relief.view('R-1')['state'], 'checked_in')

    def test_other_case_takes_slot_so_relief_is_owed(self):
        facts = {
            'R-1': dict(BASE),
        }
        case = {
            'facts': facts,
            'slots': [{'slot': 'P-1', 'cabinet': 'practice', 'category': 'synthetic', 'available': False},
                      {'slot': 'P-2', 'cabinet': 'other', 'category': 'synthetic'}],
            'operations': [
                {'op': 'claim', 'reservation': 'R-1'},
                {'op': 'return', 'reservation': 'R-1'},
                {'op': 'adjudicate', 'reservation': 'R-1'},
                {'op': 'relief', 'reservation': 'R-1', 'pupil': 'S-1', 'category': 'synthetic', 'cabinet': 'practice', 'as_of': '2026-12-02'},
            ],
        }
        bench = Workbench(_register(), case).run(case['operations'])
        self.assertEqual(bench.relief.view('R-1')['state'], 'owed')
        check = {'op': 'check_in', 'reservation': 'R-1', 'stage': 'other', 'cabinet': 'other', 'as_of': '2026-12-02'}
        bench.run([check])
        self.assertEqual(bench.results['R-1']['check_in'], 'refused: no open practice appointment')

    def test_adjudication_requires_a_real_claim_and_return(self):
        case = {
            'facts': {'R-1': dict(BASE)},
            'operations': [{'op': 'adjudicate', 'reservation': 'R-1'}],
        }
        bench = Workbench(_register(), case).run(case['operations'])
        self.assertEqual(bench.results['R-1']['adjudication'], 'refused: no claim and return on record')
        self.assertNotIn('relief', bench.results['R-1'])

    def test_witness_seat_and_unseen_exemption_in_cabinet(self):
        case = {
            'facts': {'R-1': dict(BASE)},
            'operations': [
                {'op': 'claim', 'reservation': 'R-1'},
                {'op': 'witness_seat', 'reservation': 'R-1', 'regime': 'legacy',
                 'result': {'eligible': True}, 'as_of': '2026-12-02'},
                {'op': 'witness_replay', 'reservation': 'R-1', 'exemption': 'EX-late'},
            ],
        }
        bench = Workbench(_register(), case).run(case['operations'])
        self.assertEqual(bench.evidence.refusals[-1]['reason'], 'exemption_unseen_by_witness')

    def test_custody_held_then_purged_and_reverify_uses_approved_exception(self):
        case = {
            'facts': {'R-1': dict(BASE)},
            'operations': [
                {'op': 'custody', 'reservation': 'R-1', 'checked_in_on': '2026-12-02',
                 'keep_days': 5, 'authorized': True, 'substance': {'copy': 'x'}},
                {'op': 'reverify', 'reservation': 'R-1', 'as_of': '2026-12-04', 'exception': 'EX-existing'},
                {'op': 'purge', 'as_of': '2026-12-07'},
            ],
        }
        bench = Workbench(_register(), case).run(case['operations'])
        self.assertEqual(bench.results['R-1']['reverify']['exception'], 'EX-existing')
        self.assertTrue(bench.evidence.escrows['R-1'].destroyed)

    def test_return_without_custody_authorization_keeps_nothing(self):
        case = {
            'facts': {'R-1': dict(BASE)},
            'operations': [
                {'op': 'custody', 'reservation': 'R-1', 'checked_in_on': '2026-12-02',
                 'keep_days': 5, 'authorized': False, 'substance': {'copy': 'x'}},
            ],
        }
        bench = Workbench(_register(), case).run(case['operations'])
        self.assertNotIn('R-1', bench.evidence.escrows)
        self.assertEqual(bench.evidence.refusals[-1]['reason'], 'no_custody_authorization')


class RegisterTests(unittest.TestCase):
    def test_records_capture_real_override_segment_and_return_slip(self):
        import json
        import tempfile
        from pathlib import Path
        from changebook import register as register_mod

        data = {
            'revision': 'r-1',
            'settings': {
                'borrow_category': {'owner': 'practice', 'kind': 'text', 'default': 'synthetic'},
                'caption_mode': {'owner': 'desk', 'kind': 'text', 'default': 'plain'},
            },
            'stages': {'practice': {'caption_mode': 'compact'}},
            'records': {
                'R-9': {
                    'stage': 'practice',
                    'override': {'borrow_category': 'restricted'},
                    'segment': 'SEG-9',
                    'return_slip': {'reason': 'new_config_block', 'returned': True},
                }
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'catalog.json'
            path.write_text(json.dumps(data), encoding='utf-8')
            reg = register_mod.load(path)
        record = reg.for_reservation('R-9')
        self.assertEqual(record.segment, 'SEG-9')
        self.assertEqual(record.return_slip['reason'], 'new_config_block')
        self.assertEqual(record.overrides['borrow_category'], 'restricted')
        self.assertEqual(record.applied['caption_mode'], 'compact')

    def test_record_type_errors_are_rejected(self):
        import json
        import tempfile
        from pathlib import Path
        from changebook import register as register_mod

        data = {
            'revision': 'r-1',
            'settings': {'keep_days': {'owner': 'c', 'kind': 'integer', 'default': 5}},
            'stages': {'practice': {}},
            'records': {'R-1': {'stage': 'practice', 'override': {'keep_days': 'x'}, 'segment': 'S'}},
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'catalog.json'
            path.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaises(ValueError):
                register_mod.load(path)


if __name__ == '__main__':
    unittest.main()
