from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import transaction

from accounts.roles import CLIENT

from .models import Customer


@transaction.atomic
def register_customer(*, email, password, customer_type, first_name='', last_name='', **company_fields):
    user = get_user_model().objects.create_user(
        email=email, password=password, first_name=first_name, last_name=last_name
    )
    Customer.objects.create(user=user, type=customer_type, **company_fields)
    group, _ = Group.objects.get_or_create(name=CLIENT)
    user.groups.add(group)
    return user
