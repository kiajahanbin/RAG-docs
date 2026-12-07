from django.test import TestCase
from django.core.exceptions import ValidationError
from app.core.models import Chunk, Job
from app.ingestion.services import process_job
from app.retrieval.overview import overview_chunks
from app.retrieval.comparison import evidence_coverage
from tests.integration.test_vertical_slice import VerticalSliceFixtures

class OverviewTests(VerticalSliceFixtures, TestCase):
    def test_long_overview_spans_document_and_reports_partial_coverage(self):
        doc=self.create_document()
        process_job(Job.objects.get(version=doc.current_version).pk)
        doc.current_version.chunks.all().delete()
        for i in range(40):
            Chunk.objects.create(version=doc.current_version,ordinal=i,locator=str(i),
                                 text='content ' * 150,normalized='content')
        chunks=overview_chunks(self.owner,self.org.pk,[str(doc.pk)],max_chars=6000)
        self.assertEqual(chunks[0].ordinal,0)
        self.assertEqual(chunks[-1].ordinal,39)
        self.assertLessEqual(sum(len(c.text) for c in chunks),6000)
        self.assertFalse(evidence_coverage(chunks)[0]['all_indexed_text_included'])
        with self.assertRaises(ValidationError):
            overview_chunks(self.reader,self.org.pk,[str(doc.pk)])

    def test_coverage_distinguishes_partial_page_and_omitted_page(self):
        doc=self.create_document()
        process_job(Job.objects.get(version=doc.current_version).pk)
        doc.current_version.chunks.all().delete()
        rows=[]
        for i,locator in enumerate(['page:1','page:1','page:2','page:3']):
            rows.append(Chunk.objects.create(version=doc.current_version,ordinal=i,locator=locator,text='text',normalized='text'))
        coverage=evidence_coverage([rows[0],rows[2]])[0]
        self.assertEqual(coverage['complete_locations'],1)
        self.assertEqual(coverage['partial_locations'],1)
        self.assertEqual(coverage['omitted_locations'],1)
        self.assertEqual(coverage['partial_location_labels'],['page:1'])
        self.assertEqual(coverage['omitted_location_labels'],['page:3'])
        self.assertFalse(coverage['all_indexed_text_included'])
