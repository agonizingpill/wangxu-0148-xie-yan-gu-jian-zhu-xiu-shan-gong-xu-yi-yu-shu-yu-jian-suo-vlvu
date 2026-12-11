"""异语调查公报引用的持久状态、脏输入及在线操作。"""
from tests.setup_case import Scenario


class CitationRequestsTests(Scenario):
    def test_seed_does_not_replace_live_revision(self):
        from app import seed
        self.call('withdraw-citation-request', {'code': 'R-FR', 'if_revision': 1})
        seed(self.path)
        record = self.call('get-citation-request', {'code': 'R-FR'})
        self.assertEqual((record['revision'], record['withdrawn']), (2, 1))

    def test_dirty_key_rejected(self):
        payload = {'code': 'R-FR', 'context': 'CTX-17', 'term': 'wedge detail', 'source_locale': 'en', 'target_locale': 'fr', 'decision': 'ALIGN-8', 'decision_seen': 1, 'publication': '建筑调查第 2 册'}
        payload['code'] = ' bad / internal '
        self.rejected('register-citation-request', payload, 'invalid_field')
        self.assertEqual(len(self.call('browse-citation-request')['items']), 1)

    def test_duplicate_code_keeps_original_history(self):
        self.rejected('register-citation-request', {'code': 'R-FR', 'context': 'CTX-17', 'term': 'wedge detail', 'source_locale': 'en', 'target_locale': 'fr', 'decision': 'ALIGN-8', 'decision_seen': 1, 'publication': '建筑调查第 2 册'}, 'duplicate_code')
        history = self.call('revisions-citation-request', {'code': 'R-FR'})['revisions']
        self.assertEqual([r['action'] for r in history], ['registered'])
        self.assertEqual(history[0]['snapshot']['code'], 'R-FR')

    def test_old_writer_cannot_replace_current_state(self):
        self.rejected('revise-citation-request', {'code': 'R-FR', 'if_revision': 2}, 'stale_revision')
        self.assertEqual(self.call('get-citation-request', {'code': 'R-FR'})['revision'], 1)

    def test_withdrawal_changes_online_list_but_preserves_history(self):
        self.call('withdraw-citation-request', {'code': 'R-FR', 'if_revision': 1})
        self.assertNotIn('R-FR', [row['code'] for row in self.call('browse-citation-request')['items']])
        changes = self.call('revisions-citation-request', {'code': 'R-FR'})['revisions']
        self.assertEqual([(r['revision'], r['snapshot']['withdrawn']) for r in changes], [(2, 1), (1, 0)])

    def test_unknown_filter_is_not_silently_ignored(self):
        self.rejected('browse-citation-request', {'star_meter': 1}, 'unknown_fields')
        results = self.call('browse-citation-request', {'context': 'CTX-17'}, 'viewer')['items']
        self.assertTrue(any(row['code'] == 'R-FR' for row in results))

    def test_reviewer_permissions(self):
        self.rejected('withdraw-citation-request', {'code': 'R-FR', 'if_revision': 1}, 'forbidden', 'viewer')
        self.assertEqual(self.call('get-citation-request', {'code': 'R-FR'}, 'viewer')['withdrawn'], 0)

    def test_noop_does_not_advance_revision(self):
        record = self.call('revise-citation-request', {'code': 'R-FR', 'if_revision': 1})
        self.assertEqual(record['revision'], 1)
        self.assertEqual(len(self.call('revisions-citation-request', {'code': 'R-FR'})['revisions']), 1)

    def test_withdrawn_source_line_makes_rendering_uncitable(self):
        self.call('withdraw-survey-line',{'code':'LINE-8','if_revision':1})
        result = self.call('resolve-report-citation',{'code':'R-FR'})
        self.assertEqual(result,{'status':'refer_editor','rendering':None})

    def test_decision_amendment_requires_new_citation(self):
        self.call('revise-rendering-decision',{'code':'ALIGN-8','if_revision':1,'witness':'T-17-2 annex A'})
        self.assertEqual(self.call('resolve-report-citation',{'code':'R-FR'})['status'],'refer_editor')

    def test_citation_joins_three_live_senses(self):
        result = self.call('resolve-report-citation', {'code': 'R-FR'})
        self.assertEqual(result['status'], 'ready_to_cite')
        self.assertEqual(result['rendering'], 'détail de cale')
