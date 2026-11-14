from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from integrations.delivery import DeliveryError, NovaPoshtaProvider


class Command(BaseCommand):
    help = 'Print Nova Poshta sender, contact person and sender branch IDs for the .env file.'

    def add_arguments(self, parser):
        parser.add_argument('--branch', default='', help='Branch search text in the sender city, for example "12".')

    def handle(self, *args, branch, **options):
        try:
            provider = NovaPoshtaProvider()
            senders = provider.call(
                'Counterparty', 'getCounterparties', {'CounterpartyProperty': 'Sender', 'Page': '1'}
            )
            for sender in senders:
                self.stdout.write(f'NOVA_POSHTA_SENDER_REF={sender["Ref"]}    {sender.get("Description", "")}')
                contacts = provider.call(
                    'Counterparty', 'getCounterpartyContactPersons', {'Ref': sender['Ref'], 'Page': '1'}
                )
                for contact in contacts:
                    self.stdout.write(
                        f'NOVA_POSHTA_SENDER_CONTACT_REF={contact["Ref"]}    '
                        f'{contact.get("Description", "")} {contact.get("Phones", "")}'
                    )
            if not settings.NOVA_POSHTA_SENDER_CITY_REF:
                self.stdout.write(self.style.WARNING('Set NOVA_POSHTA_SENDER_CITY_REF to list sender branches.'))
                return
            for warehouse in provider.search_warehouses(settings.NOVA_POSHTA_SENDER_CITY_REF, branch):
                self.stdout.write(f'NOVA_POSHTA_SENDER_ADDRESS_REF={warehouse.ref}    {warehouse.name}')
        except DeliveryError as error:
            raise CommandError(str(error)) from error
