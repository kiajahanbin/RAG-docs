from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = 'app.core'
    verbose_name = 'داناسند'

    def ready(self):
        from . import signals  # noqa: F401
