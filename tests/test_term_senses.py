"""异语词义标记的持久状态、脏输入及在线操作。"""
from tests.setup_case import Scenario


class TermSensesTests(Scenario):
    def test_seed_does_not_replace_live_revision(self):
        from app import seed
        self.call('withdraw-term-sense', {'code': 'SENSE-8', 'if_revision': 1})
        seed(self.path)
        record = self.call('get-term-sense', {'code': 'SENSE-8'})
        self.assertEqual((record['revision'], record['withdrawn']), (2, 1))

    def test_dirty_key_rejected(self):
        payload = {'code': 'SENSE-8', 'locale': 'en', 'phrase': 'wedge detail', 'source_line': 'LINE-8', 'lexical_note': 'structural survey note', 'canonical': 'WEDGE_NOTE', 'domain_weight': 0.93, 'source_seen': 1}
        payload['code'] = ' bad / internal '
        self.rejected('register-term-sense', payload, 'invalid_field')
        self.assertEqual(len(self.call('browse-term-sense')['items']), 4)

    def test_duplicate_code_keeps_original_history(self):
        self.rejected('register-term-sense', {'code': 'SENSE-8', 'locale': 'en', 'phrase': 'wedge detail', 'source_line': 'LINE-8', 'lexical_note': 'structural survey note', 'canonical': 'WEDGE_NOTE', 'domain_weight': 0.93, 'source_seen': 1}, 'duplicate_code')
        history = self.call('revisions-term-sense', {'code': 'SENSE-8'})['revisions']
        self.assertEqual([r['action'] for r in history], ['registered'])
        self.assertEqual(history[0]['snapshot']['code'], 'SENSE-8')

    def test_old_writer_cannot_replace_current_state(self):
        self.rejected('revise-term-sense', {'code': 'SENSE-8', 'if_revision': 2}, 'stale_revision')
        self.assertEqual(self.call('get-term-sense', {'code': 'SENSE-8'})['revision'], 1)

    def test_withdrawal_changes_online_list_but_preserves_history(self):
        self.call('withdraw-term-sense', {'code': 'SENSE-8', 'if_revision': 1})
        self.assertNotIn('SENSE-8', [row['code'] for row in self.call('browse-term-sense')['items']])
        changes = self.call('revisions-term-sense', {'code': 'SENSE-8'})['revisions']
        self.assertEqual([(r['revision'], r['snapshot']['withdrawn']) for r in changes], [(2, 1), (1, 0)])

    def test_unknown_filter_is_not_silently_ignored(self):
        self.rejected('browse-term-sense', {'star_meter': 1}, 'unknown_fields')
        results = self.call('browse-term-sense', {'locale': 'en'}, 'viewer')['items']
        self.assertTrue(any(row['code'] == 'SENSE-8' for row in results))

    def test_reviewer_permissions(self):
        self.rejected('withdraw-term-sense', {'code': 'SENSE-8', 'if_revision': 1}, 'forbidden', 'viewer')
        self.assertEqual(self.call('get-term-sense', {'code': 'SENSE-8'}, 'viewer')['withdrawn'], 0)

    def test_noop_does_not_advance_revision(self):
        record = self.call('revise-term-sense', {'code': 'SENSE-8', 'if_revision': 1})
        self.assertEqual(record['revision'], 1)
        self.assertEqual(len(self.call('revisions-term-sense', {'code': 'SENSE-8'})['revisions']), 1)

    def test_foreign_phase_profile_never_reuses_current_context(self):
        match = self.call('search-repair-senses',{'query':'wedge detail','locale':'en','context':'CTX-17'})
        self.assertEqual([row['sense'] for row in match['matches']],['SENSE-8','SENSE-8F'])
        foreign = self.call('search-repair-senses',{'query':'wedge detail','locale':'en','context':'CTX-PAINT'})
        self.assertEqual([row['sense'] for row in foreign['matches']],['SENSE-PAINT','SENSE-PAINT-F'])

    def test_same_term_different_repair_phase_not_in_results(self):
        result = self.call('search-repair-senses', {'query': 'wedge detail', 'locale': 'en', 'context': 'CTX-17'})
        self.assertEqual(result['status'], 'matches')

    def test_punctuation_does_not_force_translation(self):
        result = self.call('search-repair-senses', {'query': '$$', 'locale': 'en', 'context': 'CTX-17'})
        self.assertEqual(result['status'], 'empty_query')
