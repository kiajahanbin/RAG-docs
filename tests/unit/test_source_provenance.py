from types import SimpleNamespace
from django.test import SimpleTestCase
from app.chat.provenance import file_provenance, VERSION_POLICY
from app.chat.long_summary import batches

class SourceProvenanceTests(SimpleTestCase):
    def test_file_identity_does_not_certify_legal_edition(self):
        metadata=file_provenance(SimpleNamespace(pk='v1',number=2,sha256='a'*64))
        self.assertEqual(metadata['file_sha256'],'a'*64)
        self.assertEqual(metadata['file_version_number'],2)
        self.assertFalse(metadata['legal_edition_verified'])
        self.assertNotIn('effective_date',metadata)

    def test_same_title_or_document_does_not_merge_distinct_versions(self):
        rows=[{'id':'a','document':'same','document_id':'doc','file_version_id':'old','text':'old rule'},
              {'id':'b','document':'same','document_id':'doc','file_version_id':'new','text':'new exception'}]
        self.assertEqual(len(batches(rows)),2)
        rows[1]['file_version_id']='old'
        self.assertEqual(len(batches(rows)),1)

    def test_legacy_requests_without_version_metadata_remain_usable(self):
        rows=[{'document':'same','document_id':'a','text':'one'},
              {'document':'same','document_id':'b','text':'two'}]
        self.assertEqual(len(batches(rows)),2)
