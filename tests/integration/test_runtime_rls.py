from contextlib import contextmanager
from django.test import TestCase, override_settings
from django.db import connection,transaction
from django.urls import reverse
from app.core.models import Document,Chunk,Membership,PlatformSupervisor,Role
from app.tenancy.context import database_context
from app.ingestion.services import process_job
from app.core.models import Job
from tests.integration.test_vertical_slice import VerticalSliceFixtures


@contextmanager
def runtime():
    with transaction.atomic():
        with connection.cursor() as c:
            c.execute('SET LOCAL ROLE danasand_runtime')
        try:
            yield
        finally:
            if not connection.needs_rollback:
                with connection.cursor() as c:
                    c.execute('RESET ROLE')


class RuntimeRLSTests(VerticalSliceFixtures,TestCase):
    def test_batched_visibility_respects_current_rls_and_revocation(self):
        from app.authorization.services import visible_documents
        from app.core.models import Grant
        doc=Document.objects.create(organization=self.org,owner=self.owner,title='shared')
        Grant.objects.create(document=doc,user=self.reader,action='document.view_metadata',effect='allow')
        with runtime(),database_context(self.org.pk,self.reader.pk):
            self.assertEqual([d.pk for d in visible_documents(self.reader,self.org.pk)],[doc.pk])
        Grant.objects.filter(document=doc,user=self.reader).delete()
        with runtime(),database_context(self.org.pk,self.reader.pk):
            self.assertEqual(visible_documents(self.reader,self.org.pk),[])

    def setUp(self):
        super().setUp()
        if connection.vendor!='postgresql':
            self.skipTest('PostgreSQL RLS requires PostgreSQL')
        import sys
        from pathlib import Path
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts'))
        from database_grants import TENANT_TABLES,RUNTIME_READ,RUNTIME_AUTH_WRITE
        with connection.cursor() as c:
            c.execute('GRANT USAGE ON SCHEMA public TO danasand_runtime')
            for table in list(RUNTIME_READ)+['core_'+name for name in TENANT_TABLES]+['core_auditevent']:
                c.execute('GRANT SELECT ON '+table+' TO danasand_runtime')
            for table,permissions in RUNTIME_AUTH_WRITE.items():
                c.execute('GRANT '+permissions+' ON '+table+' TO danasand_runtime')
            for table in TENANT_TABLES:
                c.execute('GRANT INSERT,UPDATE,DELETE ON core_'+table+' TO danasand_runtime')
            c.execute('GRANT INSERT ON core_auditevent TO danasand_runtime')
            c.execute('REVOKE INSERT,UPDATE,DELETE ON core_platformsupervisor FROM danasand_runtime')
            c.execute('GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO danasand_runtime')

    def supervisor_login(self):
        import time
        PlatformSupervisor.objects.create(user=self.owner)
        self.client.force_login(self.owner)
        session=self.client.session
        session['mfa_at']=time.time()
        session.save()

    def test_supervisor_role_crud_under_runtime_rls(self):
        from app.core.models import PlatformAuditEvent
        self.supervisor_login()
        url=reverse('platform-roles')
        caps=['document.view_metadata','document.query','document.view_evidence']
        data={'organization':str(self.other.pk),'name':'custom questioner','capabilities':caps,
              'organization_documents':'on','reason':'requested role creation'}
        with runtime():
            response=self.client.post(url,data)
            self.assertEqual(response.status_code,302)
        role=Role.objects.get(organization=self.other,name=data['name'])
        self.assertEqual(set(role.capabilities),set(caps))
        self.assertTrue(role.organization_documents)
        data.update(role=role.pk,capabilities=['document.view_metadata'],name='metadata only')
        data.pop('organization_documents')
        with runtime():
            self.assertEqual(self.client.post(url,data).status_code,302)
        role.refresh_from_db()
        self.assertFalse(role.organization_documents)
        self.assertEqual(role.capabilities,['document.view_metadata'])
        with runtime():
            self.assertEqual(self.client.post(url,{'organization':str(self.other.pk),'role':role.pk,
                'action':'delete','confirmation':role.name,'reason':'remove unused role'}).status_code,302)
        self.assertFalse(Role.objects.filter(pk=role.pk).exists())
        self.assertTrue(PlatformAuditEvent.objects.filter(action='role.delete',target=str(role.pk)).exists())

    def test_supervisor_roles_validate_dependencies_tenant_and_preset(self):
        from app.authorization.catalog import PERMISSION_HELP
        from app.authorization.policy import PERMISSIONS
        self.assertEqual(set(PERMISSION_HELP),set(PERMISSIONS))
        self.supervisor_login()
        url=reverse('platform-roles')
        original=list(self.role.capabilities)
        with runtime():
            response=self.client.get(url,{'organization':str(self.org.pk),'role':self.role.pk,'preset':'questioner'})
            self.assertContains(response,'پرسش از اسناد')
            response=self.client.post(url,{'organization':str(self.org.pk),'role':self.role.pk,'action':'delete',
                'confirmation':self.role.name,'reason':'delete used role'})
            self.assertContains(response,'نقش به عضو یا دعوت‌نامه متصل است')
            for caps in [['document.query'],['platform.supervisor']]:
                response=self.client.post(url,{'organization':str(self.org.pk),'name':'invalid','capabilities':caps,'reason':'invalid permissions'})
                self.assertEqual(response.status_code,200)
                self.assertTrue(response.context['form'].errors)
            response=self.client.post(url,{'organization':str(self.other.pk),'role':self.role.pk,'name':'wrong tenant','reason':'invalid scope'})
            self.assertEqual(response.status_code,404)
        self.role.refresh_from_db()
        self.assertEqual(self.role.capabilities,original)
        self.assertFalse(Role.objects.filter(name='invalid').exists())

    def test_role_management_requires_supervisor_and_recent_mfa(self):
        self.client.force_login(self.reader)
        url=reverse('platform-roles')
        with runtime():
            self.assertEqual(self.client.get(url).status_code,404)
        self.supervisor_login()
        session=self.client.session;session['mfa_at']=0;session.save()
        with runtime():
            self.assertEqual(self.client.post(url,{'organization':str(self.org.pk),'name':'blocked'}).status_code,302)
        self.assertFalse(Role.objects.filter(name='blocked').exists())

    def test_runtime_supervisor_membership_posts_and_user_deletion(self):
        self.supervisor_login()
        other_role=Role.objects.get(organization=self.other)
        url=reverse('platform-memberships',args=[self.reader.pk])
        with runtime():
            response=self.client.post(url,{'organization':str(self.other.pk),'role':other_role.pk,'active':'on','clearance':'1','reason':'add test membership'})
            self.assertEqual(response.status_code,302)
        self.assertEqual(Membership.objects.filter(user=self.reader,active=True).count(),2)
        with runtime():
            response=self.client.post(url,{'organization':str(self.other.pk),'role':other_role.pk,'clearance':'0','reason':'disable test membership'})
            self.assertEqual(response.status_code,302)
        self.assertTrue(Membership.objects.get(user=self.reader,organization=self.org).active)
        self.assertFalse(Membership.objects.get(user=self.reader,organization=self.other).active)
        with runtime():
            response=self.client.post(reverse('platform-remove',args=['user',self.reader.pk]),{'reason':'remove test user','confirmation':self.reader.username})
            self.assertEqual(response.status_code,302)
        self.reader.refresh_from_db()
        self.assertFalse(self.reader.is_active)

    def test_runtime_supervisor_create_edit_and_suspend_user(self):
        from django.contrib.auth import get_user_model
        self.supervisor_login()
        data={'username':'managed-user','email':'managed@example.com','password':'Strong-fixture-only-293!','reason':'create test user'}
        with runtime():
            response=self.client.post(reverse('platform-create',args=['user']),data)
            self.assertEqual(response.status_code,302)
        user=get_user_model().objects.get(username='managed-user')
        data['first_name']='Managed'
        with runtime():
            self.assertEqual(self.client.post(reverse('platform-edit',args=['user',user.pk]),data).status_code,302)
            self.assertEqual(self.client.post(reverse('supervisor'),{'kind':'user','target':user.pk,'enabled':'0','reason':'suspend test user'}).status_code,302)
        user.refresh_from_db()
        self.assertEqual(user.first_name,'Managed')
        self.assertFalse(user.is_active)
        with connection.cursor() as c:
            c.execute("SELECT has_table_privilege('danasand_runtime','core_platformsupervisor','UPDATE')")
            self.assertFalse(c.fetchone()[0])

    def test_runtime_supervisor_organization_lifecycle(self):
        from app.core.models import Organization
        self.supervisor_login()
        with runtime():
            response=self.client.post(reverse('platform-create',args=['organization']),{'name':'Managed organization','owner':self.reader.pk,'contact_email':'org@example.com','storage_limit':1048576,'ai_monthly_limit':50,'reason':'create organization'})
            self.assertEqual(response.status_code,302)
        org=Organization.objects.get(name='Managed organization')
        with runtime():
            url=reverse('platform-remove',args=['organization',org.pk])
            self.assertEqual(self.client.post(url,{'action':'archive','reason':'archive organization'}).status_code,302)
            self.assertEqual(self.client.post(url,{'confirmation':org.name,'reason':'delete empty organization'}).status_code,302)
        org.refresh_from_db()
        self.assertIsNotNone(org.deleted_at)

    @override_settings(SEMANTIC_SEARCH_ENABLED=False,RERANK_ENABLED=False)
    def test_questioner_scope_matches_rls_and_never_grants_editing(self):
        from app.tenancy.role_profiles import ensure_roles
        from app.authorization.services import can
        from app.retrieval.services import search
        doc=self.create_document()
        process_job(Job.objects.get(version=doc.current_version).pk)
        role=ensure_roles(self.org)['questioner']
        Membership.objects.filter(user=self.reader,organization=self.org).update(role=role)
        with runtime(),database_context(self.org.pk,self.reader.pk,'document.query'):
            self.assertTrue(Document.objects.filter(pk=doc.pk).exists())
            self.assertTrue(can(self.reader,doc,'document.query'))
            self.assertEqual(len(search(self.reader,self.org.pk,'بودجه')),1)
            for action in ['document.upload','document.delete','document.update_metadata','document.download','document.share']:
                self.assertFalse(can(self.reader,doc,action))
        with runtime(),database_context(self.other.pk,self.reader.pk,'document.query'):
            self.assertEqual(Document.objects.count(),0)

    def test_organization_scope_respects_classification_deny_and_revocation(self):
        from app.tenancy.role_profiles import ensure_roles
        from app.core.models import Grant
        from app.authorization.services import can
        doc=self.create_document()
        Membership.objects.filter(user=self.reader,organization=self.org).update(role=ensure_roles(self.org)['questioner'])
        Document.objects.filter(pk=doc.pk).update(classification=1)
        doc.refresh_from_db()
        with runtime(),database_context(self.org.pk,self.reader.pk,'document.query'):
            self.assertFalse(can(self.reader,doc,'document.query'))
            self.assertFalse(Document.objects.filter(pk=doc.pk).exists())
        Document.objects.filter(pk=doc.pk).update(classification=0)
        doc.refresh_from_db()
        grant=Grant.objects.create(document=doc,user=self.reader,action='document.query',effect='deny')
        with runtime(),database_context(self.org.pk,self.reader.pk,'document.query'):
            self.assertFalse(can(self.reader,doc,'document.query'))
            self.assertFalse(Document.objects.filter(pk=doc.pk).exists())
        grant.delete()
        Membership.objects.filter(user=self.reader,organization=self.org).update(active=False)
        with runtime(),database_context(self.org.pk,self.reader.pk,'document.query'):
            self.assertFalse(Document.objects.filter(pk=doc.pk).exists())

    def test_create_user_with_initial_organization_and_role(self):
        from django.contrib.auth import get_user_model
        self.supervisor_login()
        for profile in ['questioner','manager']:
            with self.subTest(profile=profile),runtime():
                response=self.client.post(reverse('platform-create',args=['user']),{
                    'username':'profile-'+profile,'email':profile+'@example.com','password':'Fixture-29!long-password',
                    'organization':str(self.org.pk),'role_profile':profile,'clearance':'0','reason':'create with role'})
                self.assertEqual(response.status_code,302)
            user=get_user_model().objects.get(username='profile-'+profile)
            member=Membership.objects.get(user=user,organization=self.org)
            self.assertTrue(member.role.organization_documents)
            self.assertFalse(member.is_owner)
            self.assertEqual('members.manage' in member.role.capabilities,profile=='manager')
            self.assertEqual('document.upload' in member.role.capabilities,profile=='manager')

    def test_private_role_cannot_assign_organization_wide_scope(self):
        from app.tenancy.role_profiles import ensure_roles
        from app.tenancy.services import change_member
        from django.core.exceptions import ValidationError
        roles=ensure_roles(self.org)
        target=Membership.objects.get(user=self.reader,organization=self.org)
        with runtime(),database_context(self.org.pk,self.owner.pk):
            with self.assertRaises(ValidationError):
                change_member(self.owner,self.org.pk,target.pk,roles['questioner'].pk)
        Membership.objects.filter(user=self.owner,organization=self.org).update(role=roles['manager'])
        with runtime(),database_context(self.org.pk,self.owner.pk):
            change_member(self.owner,self.org.pk,target.pk,roles['questioner'].pk)
        target.refresh_from_db()
        self.assertEqual(target.role_id,roles['questioner'].pk)

    def test_actual_role_is_restricted_and_tenant_isolation(self):
        doc=self.create_document()
        with runtime():
            with connection.cursor() as c:
                c.execute('SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user')
                self.assertEqual(c.fetchone(),(False,False))
            self.assertEqual(Document.objects.count(),0)
            with database_context(self.org.pk,self.owner.pk):
                self.assertTrue(Document.objects.filter(pk=doc.pk).exists())
            with database_context(self.org.pk,self.outsider.pk):
                self.assertEqual(Document.objects.count(),0)
            with database_context(self.other.pk,self.owner.pk):
                self.assertEqual(Document.objects.count(),0)

    def test_real_runtime_http_library_document_and_home(self):
        doc=self.create_document()
        self.client.force_login(self.owner)
        with runtime():
            self.assertEqual(self.client.get('/').status_code,200)
            self.assertContains(self.client.get(reverse('library',args=[self.org.pk])),doc.title)
            self.assertEqual(self.client.get(reverse('document',args=[self.org.pk,doc.pk])).status_code,200)
            self.assertEqual(self.client.get(reverse('library',args=[self.other.pk])).status_code,404)

    def test_chunk_reads_require_read_or_query_action(self):
        doc=self.create_document()
        process_job(Job.objects.get(version=doc.current_version).pk)
        with runtime(),database_context(self.org.pk,self.owner.pk,'document.query'):
            self.assertEqual(Chunk.objects.count(),1)
        with runtime(),database_context(self.org.pk,self.outsider.pk,'document.query'):
            self.assertEqual(Chunk.objects.count(),0)

    def test_supervisor_does_not_gain_customer_chunks(self):
        doc=self.create_document()
        process_job(Job.objects.get(version=doc.current_version).pk)
        PlatformSupervisor.objects.create(user=self.outsider)
        with runtime(),database_context(None,self.outsider.pk,platform=True):
            self.assertTrue(Document.objects.filter(pk=doc.pk).exists())
            self.assertEqual(Chunk.objects.count(),0)

    def test_all_tenant_model_tables_have_rls(self):
        from app.core.models import Organization
        tables=[]
        from django.apps import apps
        for model in apps.get_app_config('core').get_models(include_auto_created=True):
            if any(f.name=='organization' for f in model._meta.fields):
                tables.append(model._meta.db_table)
        with connection.cursor() as c:
            for table in tables:
                c.execute('SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid=%s::regclass',[table])
                self.assertEqual(c.fetchone(),(True,True),table)

    def test_invitation_bridge_has_no_public_execute_and_requires_identity(self):
        import hashlib
        from datetime import timedelta
        from django.utils import timezone
        from app.core.models import Invitation
        self.reader.email='invited@example.com';self.reader.save()
        token=hashlib.sha256(b'fixture-invitation-token').hexdigest()
        Invitation.objects.create(organization=self.other,role=Role.objects.get(organization=self.other),email=self.reader.email,digest=token,expires_at=timezone.now()+timedelta(days=1))
        with runtime(),database_context(None,self.owner.pk):
            with connection.cursor() as c:
                c.execute('SELECT danasand_invitation_accept(%s,%s)',[token,self.reader.pk])
                self.assertFalse(c.fetchone()[0])
        with runtime(),database_context(None,self.reader.pk):
            with connection.cursor() as c:
                c.execute('SELECT danasand_invitation_accept(%s,%s)',[token,self.reader.pk])
                self.assertTrue(c.fetchone()[0])
                c.execute('SELECT danasand_invitation_accept(%s,%s)',[token,self.reader.pk])
                self.assertFalse(c.fetchone()[0])
        with connection.cursor() as c:
            c.execute("SELECT has_function_privilege('danasand_worker','danasand_invitation_accept(text,bigint)','EXECUTE')")
            self.assertFalse(c.fetchone()[0])

    def test_revoked_dependencies_cannot_disappear_from_access_checks(self):
        from app.core.models import Conversation,Message,Report,Grant
        from app.chat.services import sources_accessible
        from app.reports.services import report_accessible
        from django.utils import timezone
        from datetime import timedelta
        doc=self.create_document()
        process_job(Job.objects.get(version=doc.current_version).pk)
        conversation=Conversation.objects.create(organization=self.org,owner=self.owner)
        message=Message.objects.create(conversation=conversation,question='fixture',answer='private')
        message.dependencies.add(doc.current_version)
        report=Report.objects.create(organization=self.org,owner=self.owner,name='fixture',format='csv',expires_at=timezone.now()+timedelta(hours=1))
        report.dependencies.add(doc.current_version)
        with runtime(),database_context(self.org.pk,self.owner.pk,'document.query'):
            self.assertTrue(sources_accessible(self.owner,message))
            self.assertTrue(report_accessible(self.owner,report))
        for action in ['document.query','document.view_metadata']:
            Grant.objects.create(document=doc,user=self.owner,action=action,effect='deny')
        with runtime(),database_context(self.org.pk,self.owner.pk,'document.query'):
            self.assertEqual(message.dependencies.count(),0)
            self.assertFalse(sources_accessible(self.owner,message))
            self.assertFalse(report_accessible(self.owner,report))
