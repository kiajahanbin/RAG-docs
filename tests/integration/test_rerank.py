from unittest.mock import patch
from django.test import TestCase,override_settings,SimpleTestCase
from app.core.models import Chunk,Job,Grant
from app.ingestion.services import process_job
from app.retrieval.services import search
from app.retrieval.transactions import retrieval_transaction
from tests.integration.test_vertical_slice import VerticalSliceFixtures

@override_settings(RERANK_ENABLED=True,SEMANTIC_SEARCH_ENABLED=False,REFERENCE_RETRIEVAL_ENABLED=False)
class RerankTests(VerticalSliceFixtures,TestCase):
    def prepare(self):
        doc=self.create_document()
        process_job(Job.objects.get(version=doc.current_version).pk)
        first=Chunk.objects.get(version=doc.current_version)
        first.text=first.normalized='alpha first';first.save()
        second=Chunk.objects.create(version=doc.current_version,ordinal=1,text='alpha second',normalized='alpha second',locator='page:2')
        self.org.external_ai_classifications=[0];self.org.save()
        return doc,first,second
    def run_search(self):
        return retrieval_transaction(self.owner,self.org.pk,lambda:search(self.owner,self.org.pk,'alpha',limit=1))
    def test_order_and_one_call(self):
        doc,first,second=self.prepare()
        with patch('app.retrieval.rerank.provider_order',return_value=[1,0]) as provider:
            self.assertEqual(self.run_search(),[second])
            provider.assert_called_once()
    def test_policy_prevents_external_call(self):
        self.prepare();self.org.external_ai_classifications=[];self.org.save()
        with patch('app.retrieval.rerank.provider_order') as provider:
            self.assertEqual(len(self.run_search()),1);provider.assert_not_called()
    def test_failure_keeps_baseline(self):
        doc,first,second=self.prepare()
        with patch('app.retrieval.rerank.provider_order',side_effect=ValueError('invalid')):
            self.assertEqual(self.run_search(),[first])
    def test_revocation_during_provider_returns_no_source(self):
        doc,first,second=self.prepare()
        def provider(*args):
            Grant.objects.create(document=doc,user=self.owner,action='document.query',effect='deny')
            return [1,0]
        with patch('app.retrieval.rerank.provider_order',side_effect=provider) as api:
            self.assertEqual(self.run_search(),[]);api.assert_called_once()

@override_settings(RERANK_MODEL='test',RERANK_MODEL_ALLOWLIST=['test'],RERANK_BASE_URL='https://example.test/v1',RERANK_API_KEY='test')
class ProviderTests(SimpleTestCase):
    def test_malformed_rankings_rejected(self):
        from app.retrieval.rerank import provider_order
        for rows in [[{'index':0,'relevance_score':.5}]*2,
                     [{'index':0,'relevance_score':float('nan')},{'index':1,'relevance_score':.3}],
                     [{'index':9,'relevance_score':.2},{'index':1,'relevance_score':.3}],[]]:
            with patch('app.retrieval.rerank.httpx.Client') as client:
                client.return_value.__enter__.return_value.post.return_value.json.return_value={'results':rows}
                with self.assertRaises(ValueError):provider_order('question',['a','b'])
