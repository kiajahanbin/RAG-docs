from unittest import skipUnless
from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.test import TransactionTestCase
from app.core.models import Document, Grant, Membership, Organization, Role
from app.tenancy.context import database_context
from app.authorization.policy import PERMISSIONS


@skipUnless(connection.vendor == 'postgresql', 'Requires real PostgreSQL roles and RLS')
class RowSecurityTests(TransactionTestCase):
    def test_runtime_role_tenant_and_explicit_deny(self):
        user = get_user_model().objects.create_user('rls-user')
        a, b = Organization.objects.create(name='A'), Organization.objects.create(name='B')
        for org in (a, b):
            role = Role.objects.create(organization=org, name='reader', capabilities=sorted(PERMISSIONS))
            Membership.objects.create(organization=org, role=role, user=user)
        first = Document.objects.create(organization=a, owner=user, title='same-title')
        Document.objects.create(organization=b, owner=user, title='same-title')
        with connection.cursor() as cursor:
            cursor.execute('CREATE ROLE danasand_rls_test NOLOGIN NOSUPERUSER NOBYPASSRLS')
            cursor.execute('GRANT USAGE ON SCHEMA public TO danasand_rls_test')
            cursor.execute('GRANT SELECT ON ALL TABLES IN SCHEMA public TO danasand_rls_test')
            cursor.execute('GRANT EXECUTE ON FUNCTION danasand_platform(),danasand_scope(uuid),danasand_document_access(uuid,uuid,bigint,integer,text,uuid,text) TO danasand_rls_test')
        try:
            with database_context(a.id, user.id):
                with connection.cursor() as cursor:
                    cursor.execute('SET LOCAL ROLE danasand_rls_test')
                    cursor.execute('SELECT id FROM core_document')
                    self.assertEqual(cursor.fetchall(), [(first.id,)])
                    cursor.execute('RESET ROLE')
            Grant.objects.create(document=first, user=user, action='document.view_metadata', effect='deny')
            with database_context(a.id, user.id):
                with connection.cursor() as cursor:
                    cursor.execute('SET LOCAL ROLE danasand_rls_test')
                    cursor.execute('SELECT count(*) FROM core_document')
                    self.assertEqual(cursor.fetchone()[0], 0)
                    cursor.execute('RESET ROLE')
        finally:
            with connection.cursor() as cursor:
                cursor.execute('RESET ROLE')
                cursor.execute('DROP OWNED BY danasand_rls_test')
                cursor.execute('DROP ROLE danasand_rls_test')
