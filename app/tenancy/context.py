from contextlib import contextmanager
from django.db import connection, transaction


@contextmanager
def database_context(organization_id, user_id, action='document.view_metadata', platform=False):
    with transaction.atomic():
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                names = ('app.tenant_id', 'app.user_id', 'app.action', 'app.platform')
                old = []
                for name in names:
                    cursor.execute('SELECT current_setting(%s, true)', [name])
                    old.append(cursor.fetchone()[0] or '')
                for name, value in zip(names, (str(organization_id) if organization_id else '', str(user_id), action, '1' if platform else '0')):
                    cursor.execute('SELECT set_config(%s, %s, true)', [name, value])
            try:
                yield
            finally:
                if not connection.needs_rollback:
                    with connection.cursor() as cursor:
                        for name, value in zip(names, old):
                            cursor.execute('SELECT set_config(%s, %s, true)', [name, value])
        else:
            yield
