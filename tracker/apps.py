from django.apps import AppConfig
from django.db.backends.signals import connection_created
from django.db.models.signals import pre_migrate

# Django's tables get their own Postgres schema: Supabase publishes the `public` schema through its
# REST API, and visitors' messages and admin accounts must not be reachable there.
SCHEMA = 'django'


def use_schema(sender, connection, **kwargs):
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute(f'SET search_path TO {SCHEMA}')


def create_schema(sender, using, **kwargs):
    from django.db import connections
    connection = connections[using]
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute(f'CREATE SCHEMA IF NOT EXISTS {SCHEMA}')


class TrackerConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'tracker'

    def ready(self):
        connection_created.connect(use_schema, dispatch_uid='tracker.use_schema')
        pre_migrate.connect(create_schema, sender=self, dispatch_uid='tracker.create_schema')
