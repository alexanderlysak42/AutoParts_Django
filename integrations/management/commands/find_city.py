from django.core.management.base import BaseCommand, CommandError

from integrations.delivery import DeliveryError, NovaPoshtaProvider


class Command(BaseCommand):
    help = 'Search Nova Poshta cities and print their IDs.'

    def add_arguments(self, parser):
        parser.add_argument('query')

    def handle(self, *args, query, **options):
        try:
            cities = NovaPoshtaProvider().search_cities(query)
        except DeliveryError as error:
            raise CommandError(str(error)) from error
        for city in cities:
            self.stdout.write(f'{city.ref}  {city.name}')
