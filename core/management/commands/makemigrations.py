from django.core.management.commands.makemigrations import Command as BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    def write_migration_files(self, changes, update_previous_migration_paths=None):
        timestamp = timezone.now().strftime('%Y%m%d%H%M%S')
        renamed = {}
        for app_label, migrations in changes.items():
            for migration in migrations:
                new_name = f'{migration.name}_{timestamp}'
                renamed[(app_label, migration.name)] = (app_label, new_name)
                migration.name = new_name
        for migrations in changes.values():
            for migration in migrations:
                migration.dependencies = [renamed.get(dependency, dependency) for dependency in migration.dependencies]
        super().write_migration_files(changes, update_previous_migration_paths)
