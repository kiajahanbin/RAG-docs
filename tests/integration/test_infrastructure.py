import hashlib,json
from pathlib import Path
from unittest.mock import patch
from django.test import TestCase,override_settings
from django.core.exceptions import ValidationError
from django.core.management import call_command
from app.core.models import Membership,Role,PlatformSupervisor,ChunkEmbedding,Chunk,Job
from app.core.platform_memberships import save_membership
from app.ingestion.services import process_job
from app.retrieval.services import search as raw_search
from app.retrieval.transactions import retrieval_transaction


def search(user, organization_id, question):
    return retrieval_transaction(user, organization_id,
                                 lambda: raw_search(user, organization_id, question))
from tests.integration.test_vertical_slice import VerticalSliceFixtures


class InfrastructureTests(VerticalSliceFixtures,TestCase):
    def test_membership_multiple_organizations_and_wrong_role(self):
        PlatformSupervisor.objects.create(user=self.owner)
        other_role=Role.objects.get(organization=self.other)
        save_membership(self.owner,self.reader.pk,self.other.pk,other_role.pk,True,1,'second organization')
        self.assertEqual(Membership.objects.filter(user=self.reader,active=True).count(),2)
        with self.assertRaises(ValidationError):
            save_membership(self.owner,self.reader.pk,self.org.pk,other_role.pk,True,0,'invalid role')
        save_membership(self.owner,self.reader.pk,self.other.pk,other_role.pk,False,1,'leave organization')
        self.assertTrue(Membership.objects.get(user=self.reader,organization=self.org).active)

    @override_settings(SEMANTIC_SEARCH_ENABLED=True,EMBEDDING_MODEL='test-embed',EMBEDDING_MODEL_ALLOWLIST=['test-embed'])
    def test_semantic_synonym_stale_hash_and_policy(self):
        doc=self.create_document()
        process_job(Job.objects.get(version=doc.current_version).pk)
        chunk=Chunk.objects.get(version=doc.current_version)
        self.org.external_ai_classifications=[0];self.org.save()
        ChunkEmbedding.objects.create(chunk=chunk,model='test-embed',vector=[1.0,0.0],content_hash=hashlib.sha256(chunk.text.encode()).hexdigest())
        with patch('app.retrieval.semantic.vectors',return_value=[[1.0,0.0]]):
            self.assertEqual(search(self.owner,self.org.pk,'پرسش مترادف بدون واژه مشترک')[0].pk,chunk.pk)
            self.assertEqual(search(self.reader,self.org.pk,'پرسش مترادف'),[])
            ChunkEmbedding.objects.filter(chunk=chunk).update(content_hash='0'*64)
            self.assertEqual(search(self.owner,self.org.pk,'پرسش مترادف'),[])
        self.org.external_ai_classifications=[];self.org.save()
        with patch('app.retrieval.semantic.vectors') as vectors:
            with self.assertRaises(ValidationError):
                search(self.owner,self.org.pk,'پرسش مترادف')
            vectors.assert_not_called()

    def test_newer_deletion_journal_prevents_resurrection(self):
        doc=self.create_document();key=doc.current_version.storage_key
        from app.accounts.security import cipher
        file=Path(self.temp.name)/'journal.fernet'
        file.write_bytes(cipher().encrypt(json.dumps([{'document_id':str(doc.pk),'keys':[key],'completed':True}]).encode()))
        call_command('replay_deletion_journal',str(file))
        doc.refresh_from_db()
        self.assertEqual(doc.lifecycle,'PURGED')
        self.assertFalse((Path(self.temp.name)/key).exists())

    def test_metrics_are_explicit(self):
        from app.retrieval.evaluation import retrieval_metrics
        self.assertEqual(retrieval_metrics(['wrong','right'],['right']),{'recall':1,'reciprocal_rank':0.5})

    @override_settings(PRIVATE_STORAGE_BACKEND='s3',S3_BUCKET='private-test',S3_PREFIX='private',S3_ENCRYPTION='AES256')
    def test_storage_roundtrip_and_version_erasure(self):
        from app.documents.storage import publish,open_file,local_file,delete,exists
        from unittest.mock import MagicMock
        from io import BytesIO
        source=Path(self.temp.name)/'source.bin';source.write_bytes(b'private-content')
        api=MagicMock()
        api.download_fileobj.side_effect=lambda bucket,key,target:target.write(b'private-content')
        api.download_file.side_effect=lambda bucket,key,path:Path(path).write_bytes(b'private-content')
        api.get_paginator.return_value.paginate.return_value=[{'Versions':[{'Key':'private/org/file.bin','VersionId':'v1'}]}]
        api.delete_objects.return_value={}
        with patch('app.documents.storage.client',return_value=api):
            publish('org/file.bin',source)
            self.assertEqual(api.upload_file.call_args.kwargs['ExtraArgs']['ServerSideEncryption'],'AES256')
            with open_file('org/file.bin') as stream:
                self.assertEqual(stream.read(),b'private-content')
            with local_file('org/file.bin') as path:
                self.assertEqual(path.read_bytes(),b'private-content')
            self.assertFalse(path.exists())
            delete('org/file.bin')
            api.delete_objects.assert_called_once()
            api.delete_object.assert_not_called()
        with self.assertRaises(ValidationError):
            open_file('../outside')
