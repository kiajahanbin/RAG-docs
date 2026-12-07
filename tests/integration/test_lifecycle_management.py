import time
from django.test import TestCase
from django.urls import reverse
from django.core.exceptions import ValidationError
from django.http import Http404
from django.contrib.auth import get_user_model
from app.core.models import PlatformSupervisor,Organization,Membership,UserTombstone,Folder,Role
from app.core.lifecycle import save_user,save_organization,delete_user,archive_organization,delete_organization
from app.core.supervisor import change_status
from app.tenancy.resources import save_resource
from tests.integration.test_vertical_slice import VerticalSliceFixtures


class LifecycleTests(VerticalSliceFixtures,TestCase):
    def setUp(self):
        super().setUp()
        PlatformSupervisor.objects.create(user=self.outsider)
        self.client.force_login(self.outsider)
        session=self.client.session;session['mfa_at']=time.time();session.save()

    def test_create_and_edit_user_and_organization(self):
        user=save_user(self.outsider,{'username':'newperson','email':'new@example.com','password':'long-safe-pass-273!'},'provision')
        org=save_organization(self.outsider,{'name':'new org','owner':user.pk},'provision')
        self.assertTrue(Membership.objects.get(user=user,organization=org).is_owner)
        response=self.client.get(reverse('platform-edit',args=['organization',org.pk]))
        self.assertEqual(response.status_code,200)
        response=self.client.post(reverse('platform-edit',args=['organization',org.pk]),{'name':'updated','contact_email':'test@example.com','storage_limit':'2048','ai_monthly_limit':'50','reason':'update quota'})
        self.assertEqual(response.status_code,302)
        org.refresh_from_db();self.assertEqual(org.name,'updated')
        self.assertEqual(org.ai_monthly_limit,50)

    def test_delete_requires_transfer_and_revokes_account(self):
        doc=self.create_document()
        Membership.objects.filter(user=self.owner,organization=self.org).update(is_owner=True)
        with self.assertRaises(ValidationError):
            delete_user(self.outsider,self.owner.pk,'offboarding',{},self.owner.username)
        self.owner.refresh_from_db();self.assertTrue(self.owner.is_active)
        successor=Membership.objects.get(user=self.reader,organization=self.org)
        delete_user(self.outsider,self.owner.pk,'offboarding',{str(self.org.pk):successor.pk},self.owner.username)
        doc.refresh_from_db();self.owner.refresh_from_db();successor.refresh_from_db()
        self.assertEqual(doc.owner_id,self.reader.pk)
        self.assertTrue(successor.is_owner)
        self.assertFalse(self.owner.is_active)
        self.assertFalse(self.owner.has_usable_password())
        self.assertTrue(UserTombstone.objects.filter(user=self.owner).exists())
        with self.assertRaises(ValidationError):
            change_status(self.outsider,'user',self.owner.pk,True,'reactivate')

    def test_archive_delete_guards(self):
        doc=self.create_document()
        archive_organization(self.outsider,self.org.pk,'offboarding')
        with self.assertRaises(ValidationError):
            delete_organization(self.outsider,self.org.pk,'offboarding',self.org.name)
        with self.assertRaises(ValidationError):
            change_status(self.outsider,'organization',self.org.pk,True,'reactivate')
        archive_organization(self.outsider,self.org.pk,'return',restore=True)
        self.org.refresh_from_db();self.assertTrue(self.org.active)

    def test_platform_routes_require_role_and_mfa(self):
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(reverse('platform-create',args=['user'])).status_code,404)
        with self.assertRaises(Http404):
            save_user(self.reader,{},'unauthorized')
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse('platform-create',args=['user'])).status_code,302)

    def test_tenant_resources_cannot_cross_tenant_or_cycle(self):
        folder=save_resource(self.owner,self.org.pk,'folder',{'name':'root'})
        child=save_resource(self.owner,self.org.pk,'folder',{'name':'child','parent':str(folder.pk)})
        with self.assertRaises(ValidationError):
            save_resource(self.owner,self.org.pk,'folder',{'name':'root','parent':str(child.pk)},folder.pk)
        with self.assertRaises(Http404):
            save_resource(self.outsider,self.other.pk,'folder',{'name':'stolen'},folder.pk)
        with self.assertRaises(ValidationError):
            save_resource(self.owner,self.org.pk,'folder',{},folder.pk,delete=True)
        role=save_resource(self.owner,self.org.pk,'role',{'name':'limited','capabilities':['document.read']})
        save_resource(self.owner,self.org.pk,'role',{},role.pk,delete=True)
        self.assertFalse(Role.objects.filter(pk=role.pk).exists())

    def test_resource_forms_render_and_save(self):
        self.client.force_login(self.owner)
        session=self.client.session;session['mfa_at']=time.time();session.save()
        for kind in ['role','team','folder']:
            url=reverse('tenant-resources',args=[self.org.pk,kind])
            self.assertEqual(self.client.get(url).status_code,200)
            self.assertEqual(self.client.post(url,{'name':'new '+kind}).status_code,302)

    def test_deleted_user_invitation_cannot_recreate_access(self):
        from datetime import timedelta
        from django.utils import timezone
        from app.core.models import Invitation
        self.reader.email='reader@example.com';self.reader.save()
        invitation=Invitation.objects.create(organization=self.org,email=self.reader.email,role=self.role,digest='a'*64,expires_at=timezone.now()+timedelta(days=1))
        delete_user(self.outsider,self.reader.pk,'offboarding',{},self.reader.username)
        invitation.refresh_from_db()
        self.assertLessEqual(invitation.expires_at,timezone.now())
