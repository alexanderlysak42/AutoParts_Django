from django.core.management import BaseCommand

from accounts.services import sync_roles

from django.utils.translation import gettext as _, gettext


class Command(BaseCommand):
    help = _('Sync roles')
    def handle(self, *args, **options):
        sync_roles()
        self.stdout.write(self.style.SUCCESS(gettext('Roles synchronized')))