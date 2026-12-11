"""调查报告原文行的持久状态、脏输入及在线操作。"""
from tests.setup_case import Scenario


class SourceLinesTests(Scenario):
    def test_seed_does_not_replace_live_revision(self):
        from app import seed
        self.call('withdraw-survey-line', {'code': 'LINE-8', 'if_revision': 1})
        seed(self.path)
        record = self.call('get-survey-line', {'code': 'LINE-8'})
        self.assertEqual((record['revision'], record['withdrawn']), (2, 1))

    def test_dirty_key_rejected(self):
        payload = {'code': 'LINE-8', 'context': 'CTX-17', 'locale': 'zh', 'transcription': '梁端楔部留样记录', 'paragraph': 8, 'source_ref': 'SURVEY-17', 'confirmed': 1, 'certainty': 0.95, 'context_seen': 1}
        payload['code'] = ' bad / internal '
        self.rejected('register-survey-line', payload, 'invalid_field')
        self.assertEqual(len(self.call('browse-survey-line')['items']), 2)

    def test_duplicate_code_keeps_original_history(self):
        self.rejected('register-survey-line', {'code': 'LINE-8', 'context': 'CTX-17', 'locale': 'zh', 'transcription': '梁端楔部留样记录', 'paragraph': 8, 'source_ref': 'SURVEY-17', 'confirmed': 1, 'certainty': 0.95, 'context_seen': 1}, 'duplicate_code')
        history = self.call('revisions-survey-line', {'code': 'LINE-8'})['revisions']
        self.assertEqual([r['action'] for r in history], ['registered'])
        self.assertEqual(history[0]['snapshot']['code'], 'LINE-8')

    def test_old_writer_cannot_replace_current_state(self):
        self.rejected('revise-survey-line', {'code': 'LINE-8', 'if_revision': 2}, 'stale_revision')
        self.assertEqual(self.call('get-survey-line', {'code': 'LINE-8'})['revision'], 1)

    def test_withdrawal_changes_online_list_but_preserves_history(self):
        self.call('withdraw-survey-line', {'code': 'LINE-8', 'if_revision': 1})
        self.assertNotIn('LINE-8', [row['code'] for row in self.call('browse-survey-line')['items']])
        changes = self.call('revisions-survey-line', {'code': 'LINE-8'})['revisions']
        self.assertEqual([(r['revision'], r['snapshot']['withdrawn']) for r in changes], [(2, 1), (1, 0)])

    def test_unknown_filter_is_not_silently_ignored(self):
        self.rejected('browse-survey-line', {'star_meter': 1}, 'unknown_fields')
        results = self.call('browse-survey-line', {'context': 'CTX-17'}, 'viewer')['items']
        self.assertTrue(any(row['code'] == 'LINE-8' for row in results))

    def test_reviewer_permissions(self):
        self.rejected('withdraw-survey-line', {'code': 'LINE-8', 'if_revision': 1}, 'forbidden', 'viewer')
        self.assertEqual(self.call('get-survey-line', {'code': 'LINE-8'}, 'viewer')['withdrawn'], 0)

    def test_noop_does_not_advance_revision(self):
        record = self.call('revise-survey-line', {'code': 'LINE-8', 'if_revision': 1})
        self.assertEqual(record['revision'], 1)
        self.assertEqual(len(self.call('revisions-survey-line', {'code': 'LINE-8'})['revisions']), 1)

    def test_verified_source_with_current_context(self):
        result = self.call('check-survey-line', {'code': 'LINE-8'})
        self.assertEqual(result['status'], 'citable')
        self.assertEqual(result['paragraph'], 8)

    def test_too_high_required_confidence_is_review(self):
        result = self.call('check-survey-line', {'code': 'LINE-8', 'minimum_confidence': 0.99})
        self.assertEqual(result['status'], 'unclear_source')
