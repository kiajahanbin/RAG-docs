from django.test import TestCase, SimpleTestCase
from app.core.models import Chunk, Job
from app.ingestion.services import process_job
from app.retrieval.services import lexical_search
from app.retrieval.query import query_groups
from app.retrieval.text import normalize
from tests.integration.test_vertical_slice import VerticalSliceFixtures

class QueryTests(SimpleTestCase):
    def test_question_words_removed_but_negation_preserved(self):
        self.assertEqual(query_groups('مالیات مستقیم چیست؟'), [('مالیات',), ('مستقیم',)])
        self.assertIn(('نیست',),query_groups('چه کسی مشمول نیست؟'))

class RankedRetrievalTests(VerticalSliceFixtures, TestCase):
    def test_scope_beats_repetition_and_stays_authorized(self):
        doc=self.create_document()
        process_job(Job.objects.get(version=doc.current_version).pk)
        doc.refresh_from_db()
        doc.current_version.chunks.all().delete()
        relevant='قانون مالیات مستقیم. اشخاص زیر مشمول پرداخت مالیات هستند: اشخاص حقیقی و حقوقی.'
        distractor=('مالیات مستقیم ' * 90)+'مراجع وصول'
        expected=Chunk.objects.create(version=doc.current_version,ordinal=0,locator='page:1',text=relevant,normalized=normalize(relevant))
        Chunk.objects.create(version=doc.current_version,ordinal=1,locator='page:2',text=distractor,normalized=normalize(distractor))
        for question in ['مالیات مستقیم چیست؟','چه افرادی مشمول مالیات هستند؟','افراد مشمول مالیات']:
            self.assertEqual(lexical_search(self.owner,self.org.pk,question,[str(doc.pk)])[0].pk,expected.pk)
            self.assertEqual(lexical_search(self.reader,self.org.pk,question,[str(doc.pk)]),[])


    def test_staff_paraphrase_retrieves_employee_policy(self):
        doc = self.create_document()
        process_job(Job.objects.get(version=doc.current_version).pk)
        doc.refresh_from_db()
        doc.current_version.chunks.all().delete()
        text = 'کارکنان در هر سال ۲۶ روز مرخصی استحقاقی دارند.'
        expected = Chunk.objects.create(version=doc.current_version, ordinal=0,
            locator='page:1', text=text, normalized=normalize(text))
        hits = lexical_search(self.owner, self.org.pk,
            'سقف تعطیلات سالانه پرسنل چقدر است؟', [str(doc.pk)])
        self.assertTrue(hits)
        self.assertEqual(hits[0].pk, expected.pk)


    def reference_fixture(self):
        doc=self.create_document()
        process_job(Job.objects.get(version=doc.current_version).pk)
        doc.refresh_from_db()
        doc.current_version.chunks.all().delete()
        texts=['مهلت اعتراض طبق ماده ۲۷ تعیین می‌شود.',
               'ماده ۲۷: مدت مقرر سی روز است. شرایط تمدید مطابق ماده ۳۱ است.',
               'ماده ۳۱: در بیماری مهلت ده روز افزایش می‌یابد.']
        rows=[Chunk.objects.create(version=doc.current_version,ordinal=i,locator=f'page:{i+1}',
              text=text,normalized=normalize(text)) for i,text in enumerate(texts)]
        return doc,rows

    def test_reference_hops_find_evidence_missed_by_lexical_search(self):
        from app.retrieval.multihop import expand_references
        doc,rows=self.reference_fixture()
        baseline=lexical_search(self.owner,self.org.pk,'اعتراض',[str(doc.pk)])
        self.assertEqual([c.pk for c in baseline],[rows[0].pk])
        expanded=expand_references(self.owner,self.org.pk,baseline)
        self.assertEqual([c.pk for c in expanded],[c.pk for c in rows])

    def test_reference_search_opt_in_and_permission_boundary(self):
        from app.retrieval.services import search
        doc,rows=self.reference_fixture()
        with self.settings(SEMANTIC_SEARCH_ENABLED=False,REFERENCE_RETRIEVAL_ENABLED=False):
            self.assertEqual(len(search(self.owner,self.org.pk,'اعتراض',[str(doc.pk)])),1)
        with self.settings(SEMANTIC_SEARCH_ENABLED=False,REFERENCE_RETRIEVAL_ENABLED=True):
            self.assertEqual(len(search(self.owner,self.org.pk,'اعتراض',[str(doc.pk)])),3)
            self.assertEqual(search(self.reader,self.org.pk,'اعتراض',[str(doc.pk)]),[])
            self.assertEqual(search(self.owner,self.org.pk,'اعتراض',[]),[])

    def test_uncertain_numbers_and_ambiguous_targets_are_not_followed(self):
        from app.retrieval.multihop import expand_references
        doc,rows=self.reference_fixture()
        doc.current_version.extraction_stats={'numeric_accuracy_unverified':True}
        doc.current_version.save()
        seeds=list(Chunk.objects.filter(pk=rows[0].pk).select_related('version__document'))
        self.assertEqual(len(expand_references(self.owner,self.org.pk,seeds)),1)
        doc.current_version.extraction_stats={};doc.current_version.save()
        Chunk.objects.create(version=doc.current_version,ordinal=9,locator='page:9',
            text='ماده ۲۷: متن متفاوت',normalized=normalize('ماده ۲۷: متن متفاوت'))
        seeds=list(Chunk.objects.filter(pk=rows[0].pk).select_related('version__document'))
        self.assertEqual(len(expand_references(self.owner,self.org.pk,seeds)),1)

    def test_article_suffix_is_not_confused_with_base_article(self):
        from app.retrieval.multihop import expand_references
        doc,rows=self.reference_fixture()
        rows[0].text='اعتراض طبق ماده ۲۷ مکرر است.'
        rows[0].normalized=normalize(rows[0].text);rows[0].save()
        self.assertEqual(len(expand_references(self.owner,self.org.pk,[rows[0]])),1)


    def test_reference_loop_stops_after_two_rounds(self):
        from app.retrieval.multihop import expand_references
        doc,rows=self.reference_fixture()
        rows[2].text+=' تکمیل طبق ماده ۴۱ است.'
        rows[2].normalized=normalize(rows[2].text);rows[2].save()
        extra=Chunk.objects.create(version=doc.current_version,ordinal=3,locator='page:4',
            text='ماده ۴۱: جزئیات دیگر',normalized=normalize('ماده ۴۱: جزئیات دیگر'))
        result=expand_references(self.owner,self.org.pk,[rows[0]])
        self.assertEqual(len(result),3)
        self.assertNotIn(extra.pk,[c.pk for c in result])

    def test_reference_never_searches_other_document(self):
        from app.retrieval.multihop import expand_references
        doc,rows=self.reference_fixture()
        other=self.create_document()
        process_job(Job.objects.get(version=other.current_version).pk)
        Chunk.objects.create(version=other.current_version,ordinal=99,locator='page:9',
            text=rows[1].text,normalized=rows[1].normalized)
        Chunk.objects.filter(pk__in=[rows[1].pk,rows[2].pk]).delete()
        self.assertEqual(len(expand_references(self.owner,self.org.pk,[rows[0]])),1)


    def test_reference_expansion_never_evicts_original_evidence(self):
        from app.retrieval.multihop import expand_references
        doc,rows=self.reference_fixture()
        unrelated=Chunk.objects.create(version=doc.current_version,ordinal=8,locator='page:8',
            text='شاهد مستقل مهم',normalized=normalize('شاهد مستقل مهم'))
        original=[rows[0],unrelated]
        self.assertEqual(expand_references(self.owner,self.org.pk,original,limit=2),original)
        expanded=expand_references(self.owner,self.org.pk,original,limit=3)
        self.assertEqual(expanded[:2],original)
        self.assertEqual(len(expanded),3)

    def test_full_baseline_still_follows_references_without_eviction(self):
        from app.retrieval.services import search
        doc, rows = self.reference_fixture()
        for i in range(7):
            text = f'اعتراض و راهنمای عمومی بخش {i}'
            Chunk.objects.create(version=doc.current_version, ordinal=10+i,
                locator=f'page:{10+i}', text=text, normalized=normalize(text))
        baseline = lexical_search(self.owner,self.org.pk,'اعتراض',[str(doc.pk)])
        self.assertEqual(len(baseline),8)
        with self.settings(SEMANTIC_SEARCH_ENABLED=False,REFERENCE_RETRIEVAL_ENABLED=True):
            expanded = search(self.owner,self.org.pk,'اعتراض',[str(doc.pk)])
        self.assertEqual([c.pk for c in expanded[:8]],[c.pk for c in baseline])
        self.assertEqual([c.pk for c in expanded[8:]],[rows[1].pk,rows[2].pk])
        self.assertLessEqual(len(expanded),12)
        doc.current_version.extraction_stats={'numeric_accuracy_unverified':True}
        doc.current_version.save()
        with self.settings(SEMANTIC_SEARCH_ENABLED=False,REFERENCE_RETRIEVAL_ENABLED=True):
            guarded = search(self.owner,self.org.pk,'اعتراض',[str(doc.pk)])
        self.assertEqual([c.pk for c in guarded],[c.pk for c in baseline])
