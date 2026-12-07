import hashlib
from unittest.mock import patch
from django.test import TestCase,override_settings
from django.db import connection
from app.core.models import Chunk,ChunkEmbedding,Job
from app.ingestion.services import process_job
from app.retrieval.transactions import retrieval_transaction
from app.retrieval.semantic import search
from tests.integration.test_vertical_slice import VerticalSliceFixtures

@override_settings(SEMANTIC_SEARCH_ENABLED=True,EMBEDDING_MODEL='vector-test')
class PgvectorTests(VerticalSliceFixtures,TestCase):
    def test_sql_ranking_filters_stale_and_wrong_dimensions_before_limit(self):
        doc=self.create_document();process_job(Job.objects.get(version=doc.current_version).pk)
        first=Chunk.objects.get(version=doc.current_version)
        self.org.external_ai_classifications=[0];self.org.save()
        for ordinal,vector,stale in [(1,[.8,.6],False),(2,[1.,0.],True),(3,[1.,0.,0.],False)]:
            c=Chunk.objects.create(version=doc.current_version,ordinal=ordinal,locator='test',text=str(ordinal),normalized=str(ordinal))
            ChunkEmbedding.objects.create(chunk=c,model='vector-test',vector=vector,content_hash='stale' if stale else hashlib.sha256(c.text.encode()).hexdigest())
        row=ChunkEmbedding.objects.create(chunk=first,model='vector-test',vector=[1.,0.],content_hash=hashlib.sha256(first.text.encode()).hexdigest())
        row.refresh_from_db();self.assertEqual(row.vector,[1.,0.])
        with patch('app.retrieval.semantic.vectors',return_value=[[1.,0.]]):
            hits=retrieval_transaction(self.owner,self.org.pk,lambda:search(self.owner,self.org.pk,'test',limit=2))
        self.assertEqual(len(hits),2);self.assertEqual(hits[0],first);self.assertEqual(hits[1].ordinal,1)
        with connection.cursor() as cursor:
            cursor.execute("SELECT udt_name FROM information_schema.columns WHERE table_name='core_chunkembedding' AND column_name='vector'")
            self.assertEqual(cursor.fetchone()[0],'vector')
