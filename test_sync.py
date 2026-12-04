import unittest
from unittest.mock import patch
import sync

class Tests(unittest.TestCase):
    def test_personal_fields_excluded(self):
        issue={'title':'A','number':1,'html_url':'https://github.com/o/r/issues/1','state':'open','labels':[],'updated_at':'2026-12-03T10:00:00Z'}
        desired=sync.properties(issue,'o/r')
        self.assertFalse({'Work next','Personal priority','Planning status','Personal notes'} & desired.keys())
        page={'properties':{**desired,'Work next':{'checkbox':True}}}
        self.assertEqual(sync.changes(page,desired),{})
        issue['state']='closed'
        self.assertEqual(set(sync.changes(page,sync.properties(issue,'o/r'))),{'GitHub status'})
    def test_multi_select_labels(self):
        labels=[{'name':'Unassessed'},{'name':'bug'},{'name':'a,b'},{'name':'a%2Cb'}]
        desired=sync.label_property(labels,'multi_select')
        self.assertEqual({x['name'] for x in desired['multi_select']},{'Unassessed','bug','a%2Cb','a%252Cb'})
        current={'multi_select':list(reversed(desired['multi_select']))}
        self.assertEqual(sync.changes({'properties':{'Labels':current}},{'Labels':desired}),{})
        self.assertEqual(sync.changes({'properties':{'Labels':current}},{'Labels':sync.label_property([], 'multi_select')}),{'Labels':{'multi_select':[]}})
    def test_label_schema_detection(self):
        with patch.object(sync,'source_id',return_value='test'), patch.object(sync,'notion') as notion:
            for kind in ('rich_text','multi_select'):
                notion.return_value={'properties':{'Labels':{'type':kind}}}
                self.assertEqual(sync.label_kind(),kind)
            notion.return_value={'properties':{'Labels':{'type':'number'}}}
            with self.assertRaisesRegex(RuntimeError,'Labels must be'):
                sync.label_kind()
    def test_data_source_requires_configuration(self):
        with patch.dict(sync.os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError): sync.source_id()
        with patch.dict(sync.os.environ, {'NOTION_DATA_SOURCE_ID':'00000000-0000-4000-8000-000000000001'}, clear=True):
            self.assertEqual(sync.source_id(), '00000000-0000-4000-8000-000000000001')
    def test_owner_tokens_case_insensitive(self):
        with patch.dict(sync.os.environ, {'GITHUB_TOKENS_JSON':'{"Example-Owner":"test-owner-token"}','GITHUB_TOKEN':'test-fallback'}, clear=True):
            self.assertEqual(sync.github_token('example-owner/repo'),'test-owner-token')
            self.assertEqual(sync.github_token('other/repo'),'test-fallback')
    def test_malformed_token_map_fails_without_leaking_value(self):
        with patch.dict(sync.os.environ, {'GITHUB_TOKENS_JSON':'invalid-test-value'}, clear=True):
            with self.assertRaises(RuntimeError) as exc:
                sync.github_token('example-owner/repo')
            self.assertNotIn('invalid-test-value',str(exc.exception))
    def test_pagination_excludes_prs(self):
        with patch.object(sync,'github',side_effect=[[{'number':n} for n in range(99)]+[{'pull_request':{}}],[{'number':100}]]):
            self.assertEqual(len(list(sync.open_issues('o/r'))),100)
    def test_duplicate_rows_fail_closed(self):
        row={'properties':{'GitHub link':{'url':'https://github.com/o/r/issues/1'}}}
        with patch.object(sync,'source_id',return_value='00000000-0000-4000-8000-000000000001'), patch.object(sync,'notion',return_value={'results':[row,row],'has_more':False}):
            with self.assertRaisesRegex(RuntimeError, 'Duplicate GitHub link'): sync.rows()
    def test_failed_listing_no_writes(self):
        with patch.dict(sync.os.environ,{'GITHUB_REPOSITORIES':'o/r'}), patch.object(sync,'label_kind',return_value='rich_text'), patch.object(sync,'rows',return_value={}), patch.object(sync,'github',side_effect=RuntimeError('HTTP 403')), patch.object(sync,'notion') as notion:
            self.assertFalse(sync.cycle())
            notion.assert_not_called()
    def test_progress_logs(self):
        with patch.dict(sync.os.environ,{'GITHUB_REPOSITORIES':'o/r','NOTION_TOKEN':'secret-test-token'}), patch.object(sync,'label_kind',return_value='rich_text'), patch.object(sync,'rows',return_value={}), patch.object(sync,'open_issues',return_value=iter([])), self.assertLogs('sync',level='INFO') as logs:
            self.assertTrue(sync.cycle())
        output=' '.join(logs.output)
        for message in ['Sync cycle started','Notion connection verified','Repository 1/1','Sync cycle complete','unchanged=0','duration=']:
            self.assertIn(message,output)
        self.assertNotIn('secret-test-token',output)
    def test_dry_run_no_writes(self):
        issue={'title':'A','number':1,'html_url':'https://github.com/o/r/issues/1','state':'open','labels':[],'updated_at':'2026-12-03T10:00:00Z'}
        with patch.dict(sync.os.environ,{'GITHUB_REPOSITORIES':'o/r'}), patch.object(sync,'label_kind',return_value='rich_text'), patch.object(sync,'rows',return_value={}), patch.object(sync,'open_issues',return_value=iter([issue])), patch.object(sync,'notion') as notion:
            self.assertTrue(sync.cycle(dry=True))
            notion.assert_not_called()

if __name__=='__main__': unittest.main()
