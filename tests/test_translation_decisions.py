"""双语编辑裁决的持久状态、脏输入及在线操作。"""
from tests.setup_case import Scenario


class TranslationDecisionsTests(Scenario):
    def test_seed_does_not_replace_live_revision(self):
        from app import seed
        self.call('withdraw-rendering-decision', {'code': 'ALIGN-8', 'if_revision': 1})
        seed(self.path)
        record = self.call('get-rendering-decision', {'code': 'ALIGN-8'})
        self.assertEqual((record['revision'], record['withdrawn']), (2, 1))

    def test_dirty_key_rejected(self):
        payload = {'code': 'ALIGN-8', 'origin': 'SENSE-8', 'destination': 'SENSE-8F', 'judgement': 'equivalent', 'origin_seen': 1, 'destination_seen': 1, 'reviewer': '木构调查编辑台', 'witness': '勘录 T-17-2 / 第 8 行'}
        payload['code'] = ' bad / internal '
        self.rejected('register-rendering-decision', payload, 'invalid_field')
        self.assertEqual(len(self.call('browse-rendering-decision')['items']), 1)

    def test_duplicate_code_keeps_original_history(self):
        self.rejected('register-rendering-decision', {'code': 'ALIGN-8', 'origin': 'SENSE-8', 'destination': 'SENSE-8F', 'judgement': 'equivalent', 'origin_seen': 1, 'destination_seen': 1, 'reviewer': '木构调查编辑台', 'witness': '勘录 T-17-2 / 第 8 行'}, 'duplicate_code')
        history = self.call('revisions-rendering-decision', {'code': 'ALIGN-8'})['revisions']
        self.assertEqual([r['action'] for r in history], ['registered'])
        self.assertEqual(history[0]['snapshot']['code'], 'ALIGN-8')

    def test_old_writer_cannot_replace_current_state(self):
        self.rejected('revise-rendering-decision', {'code': 'ALIGN-8', 'if_revision': 2}, 'stale_revision')
        self.assertEqual(self.call('get-rendering-decision', {'code': 'ALIGN-8'})['revision'], 1)

    def test_withdrawal_changes_online_list_but_preserves_history(self):
        self.call('withdraw-rendering-decision', {'code': 'ALIGN-8', 'if_revision': 1})
        self.assertNotIn('ALIGN-8', [row['code'] for row in self.call('browse-rendering-decision')['items']])
        changes = self.call('revisions-rendering-decision', {'code': 'ALIGN-8'})['revisions']
        self.assertEqual([(r['revision'], r['snapshot']['withdrawn']) for r in changes], [(2, 1), (1, 0)])

    def test_unknown_filter_is_not_silently_ignored(self):
        self.rejected('browse-rendering-decision', {'star_meter': 1}, 'unknown_fields')
        results = self.call('browse-rendering-decision', {'origin': 'SENSE-8'}, 'viewer')['items']
        self.assertTrue(any(row['code'] == 'ALIGN-8' for row in results))

    def test_reviewer_permissions(self):
        self.rejected('withdraw-rendering-decision', {'code': 'ALIGN-8', 'if_revision': 1}, 'forbidden', 'viewer')
        self.assertEqual(self.call('get-rendering-decision', {'code': 'ALIGN-8'}, 'viewer')['withdrawn'], 0)

    def test_noop_does_not_advance_revision(self):
        record = self.call('revise-rendering-decision', {'code': 'ALIGN-8', 'if_revision': 1})
        self.assertEqual(record['revision'], 1)
        self.assertEqual(len(self.call('revisions-rendering-decision', {'code': 'ALIGN-8'})['revisions']), 1)

    def test_same_lexical_order_with_other_phase_cannot_be_equivalent(self):
        self.call('revise-rendering-decision',{'code':'ALIGN-8','if_revision':1,'destination':'SENSE-PAINT-F'})
        self.assertEqual(self.call('check-rendering-decision',{'code':'ALIGN-8'})['status'],'not_equivalent')

    def test_fr_equivalent_evidence(self):
        result = self.call('check-rendering-decision', {'code': 'ALIGN-8'})
        self.assertEqual(result['status'], 'equivalent')
        self.assertEqual(result['rendering'], 'détail de cale')
