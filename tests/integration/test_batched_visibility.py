from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from django.http import Http404
from app.authorization.services import can, visible_documents
from app.core.models import Document, Folder, Grant, ScopedGrant, Team
from tests.integration.test_vertical_slice import VerticalSliceFixtures


class BatchedVisibilityTests(VerticalSliceFixtures, TestCase):
    def test_matches_single_document_policy_and_revocation(self):
        folder=Folder.objects.create(organization=self.org,owner=self.owner,name='root')
        child=Folder.objects.create(organization=self.org,owner=self.owner,name='child',parent=folder)
        docs=[Document.objects.create(organization=self.org,owner=self.owner,title=str(i),folder=child if i<3 else None) for i in range(7)]
        team=Team.objects.create(organization=self.org,name='readers');team.users.add(self.reader)
        for action in ('document.view_metadata','document.query','document.view_evidence'):
            ScopedGrant.objects.create(organization=self.org,folder=folder,team=team,action=action,effect='allow')
            Grant.objects.create(document=docs[3],user=self.reader,action=action,effect='allow')
        Grant.objects.create(document=docs[0],user=self.reader,action='document.view_evidence',effect='deny')
        ScopedGrant.objects.create(organization=self.org,document=docs[1],user=self.reader,action='document.view_metadata',effect='deny')
        Grant.objects.create(document=docs[4],user=self.reader,action='document.view_metadata',effect='allow',expires_at=timezone.now()-timedelta(seconds=1))
        docs[5].classification=2;docs[5].save()
        docs[6].lifecycle='TRASHED';docs[6].save()
        Document.objects.create(organization=self.other,owner=self.reader,title='other tenant')
        for organization_access in (False,True):
            self.role.organization_documents=organization_access;self.role.save()
            for user in (self.owner,self.reader):
                for action in ('document.view_metadata','document.query','document.restore','unknown'):
                    expected={d.pk for d in docs if can(user,d,action)}
                    self.assertEqual({d.pk for d in visible_documents(user,self.org.pk,action)},expected)
        self.role.organization_documents=False;self.role.save()
        team.users.clear();Grant.objects.filter(user=self.reader,effect='allow').delete()
        self.assertEqual(visible_documents(self.reader,self.org.pk),[])
        with self.assertRaises(Http404):
            visible_documents(self.outsider,self.org.pk)

    def test_query_count_does_not_grow_with_document_count(self):
        Document.objects.bulk_create([Document(organization=self.org,owner=self.owner,title=str(i)) for i in range(100)])
        with self.assertNumQueries(4):
            self.assertEqual(len(visible_documents(self.owner,self.org.pk)),100)
