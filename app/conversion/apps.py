from django.apps import AppConfig
from django.conf import settings


class ConversionConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'conversion'

    def ready(self):
        from . import steps  # noqa: F401 (steps registers the gene extraction steps)
        from .parsers import load_parser_packages

        load_parser_packages()

        # Development runs start with empty Celery queues
        if settings.DEBUG:
            try:
                import redis
                from celery import current_app

                current_app.control.purge()

                r = redis.from_url(settings.CELERY_BROKER_URL)
                for key in r.scan_iter("celery*"):
                    r.delete(key)
                for key in r.scan_iter("celery-task-meta*"):
                    r.delete(key)
            except Exception:
                pass
