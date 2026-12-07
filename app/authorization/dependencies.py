from django.db import connection
from app.tenancy.context import database_context

def complete_dependencies(user, organization_id, kind, resource):
    """Compare against the full dependency count so RLS cannot hide a revoked source."""
    with database_context(organization_id,user.pk,'document.query' if kind=='message' else 'document.view_metadata'):
        versions=list(resource.dependencies.select_related('document'))
        if connection.vendor=='postgresql':
            with connection.cursor() as cursor:
                cursor.execute('SELECT danasand_dependency_count(%s,%s)',[kind,resource.pk])
                if cursor.fetchone()[0]!=len(versions):
                    return None
        return versions
