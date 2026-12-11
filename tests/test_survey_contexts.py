"""调查部位和工序的持久状态、脏输入及在线操作。"""
from tests.setup_case import Scenario


class SurveyContextsTests(Scenario):
    def test_seed_does_not_replace_live_revision(self):
        from app import seed
        self.call('withdraw-survey-context', {'code': 'CTX-17', 'if_revision': 1})
        seed(self.path)
        record = self.call('get-survey-context', {'code': 'CTX-17'})
        self.assertEqual((record['revision'], record['withdrawn']), (2, 1))

    def test_dirty_key_rejected(self):
        payload = {'code': 'CTX-17', 'building': '溪里资料棚', 'part': 'lintel', 'phase': 'recording', 'sheet': 'T-17-2', 'district': 'X-COUNTY', 'seen_day': 80}
        payload['code'] = ' bad / internal '
        self.rejected('register-survey-context', payload, 'invalid_field')
        self.assertEqual(len(self.call('browse-survey-context')['items']), 2)

    def test_duplicate_code_keeps_original_history(self):
        self.rejected('register-survey-context', {'code': 'CTX-17', 'building': '溪里资料棚', 'part': 'lintel', 'phase': 'recording', 'sheet': 'T-17-2', 'district': 'X-COUNTY', 'seen_day': 80}, 'duplicate_code')
        history = self.call('revisions-survey-context', {'code': 'CTX-17'})['revisions']
        self.assertEqual([r['action'] for r in history], ['registered'])
        self.assertEqual(history[0]['snapshot']['code'], 'CTX-17')

    def test_old_writer_cannot_replace_current_state(self):
        self.rejected('revise-survey-context', {'code': 'CTX-17', 'if_revision': 2}, 'stale_revision')
        self.assertEqual(self.call('get-survey-context', {'code': 'CTX-17'})['revision'], 1)

    def test_withdrawal_changes_online_list_but_preserves_history(self):
        self.call('withdraw-survey-context', {'code': 'CTX-17', 'if_revision': 1})
        self.assertNotIn('CTX-17', [row['code'] for row in self.call('browse-survey-context')['items']])
        changes = self.call('revisions-survey-context', {'code': 'CTX-17'})['revisions']
        self.assertEqual([(r['revision'], r['snapshot']['withdrawn']) for r in changes], [(2, 1), (1, 0)])

    def test_unknown_filter_is_not_silently_ignored(self):
        self.rejected('browse-survey-context', {'star_meter': 1}, 'unknown_fields')
        results = self.call('browse-survey-context', {'building': '溪里资料棚'}, 'viewer')['items']
        self.assertTrue(any(row['code'] == 'CTX-17' for row in results))

    def test_reviewer_permissions(self):
        self.rejected('withdraw-survey-context', {'code': 'CTX-17', 'if_revision': 1}, 'forbidden', 'viewer')
        self.assertEqual(self.call('get-survey-context', {'code': 'CTX-17'}, 'viewer')['withdrawn'], 0)

    def test_noop_does_not_advance_revision(self):
        record = self.call('revise-survey-context', {'code': 'CTX-17', 'if_revision': 1})
        self.assertEqual(record['revision'], 1)
        self.assertEqual(len(self.call('revisions-survey-context', {'code': 'CTX-17'})['revisions']), 1)

    def test_same_document_not_equivalent_phase(self):
        result = self.call('compatible-survey-context', {'code': 'CTX-17', 'part': 'lintel', 'phase': 'finishing'})
        self.assertEqual(result['match'], False)
        self.assertEqual(result['differences'], ['phase'])

    def test_context_contains_survey_sheet(self):
        result = self.call('compatible-survey-context', {'code': 'CTX-17', 'part': 'lintel', 'phase': 'recording'})
        self.assertEqual(result['match'], True)
        self.assertEqual(result['sheet'], 'T-17-2')
