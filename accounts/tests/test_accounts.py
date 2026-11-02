import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import reverse

from accounts import roles
from accounts.permissions import role_required
from accounts.services import sync_staff_flag

PASSWORD = 'Str0ng-pass-phrase'
User = get_user_model()
pytestmark = pytest.mark.django_db


def test_email_is_stored_lowercase_and_unique():
    User.objects.create_user('Ivan@Example.com', PASSWORD)

    assert User.objects.get().email == 'ivan@example.com'
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create_user('IVAN@example.com', PASSWORD)


def test_create_user_requires_email():
    with pytest.raises(ValueError):
        User.objects.create_user('', PASSWORD)


def test_create_superuser_sets_flags():
    user = User.objects.create_superuser('admin@example.com', PASSWORD)

    assert user.is_staff
    assert user.is_superuser


def test_home_requires_login(client):
    response = client.get(reverse('home'))

    assert response.status_code == 302
    assert response.url == f'{reverse("login")}?next={reverse("home")}'


def test_staff_is_redirected_to_admin(client):
    staff = User.objects.create_user('staff@example.com', PASSWORD, is_staff=True)
    client.force_login(staff)

    assert client.get(reverse('home')).url == reverse('admin:index')


def test_logout_requires_post(client):
    user = User.objects.create_user('ivan@example.com', PASSWORD)
    client.force_login(user)

    assert client.get(reverse('logout')).status_code == 405
    assert client.post(reverse('logout')).url == reverse('login')
    assert '_auth_user_id' not in client.session


def test_sync_roles_is_idempotent():
    call_command('sync_roles')
    call_command('sync_roles')

    assert Group.objects.count() == len(roles.ROLE_PERMISSIONS)
    assert Group.objects.get(name=roles.ADMINISTRATOR).permissions.filter(codename='delete_customer').exists()
    assert not Group.objects.get(name=roles.CLIENT).permissions.exists()


def test_sync_staff_flag_follows_groups():
    call_command('sync_roles')
    user = User.objects.create_user('staff@example.com', PASSWORD)
    user.groups.add(Group.objects.get(name=roles.ACCOUNTANT))

    sync_staff_flag(user)
    assert User.objects.get(pk=user.pk).is_staff

    user.groups.clear()
    sync_staff_flag(user)
    assert not User.objects.get(pk=user.pk).is_staff


def test_role_required_denies_other_roles():
    call_command('sync_roles')
    user = User.objects.create_user('staff@example.com', PASSWORD)
    user.groups.add(Group.objects.get(name=roles.ACCOUNTANT))
    view = role_required(roles.SALES_MANAGER)(lambda request: HttpResponse('ok'))
    request = RequestFactory().get('/')
    request.user = user

    with pytest.raises(PermissionDenied):
        view(request)

    user.groups.add(Group.objects.get(name=roles.SALES_MANAGER))
    assert view(request).status_code == 200


def test_admin_user_add_and_role_sets_staff(admin_client):
    call_command('sync_roles')

    response = admin_client.post(
        reverse('admin:accounts_user_add'),
        {'email': 'New@example.com', 'usable_password': 'true', 'password1': PASSWORD, 'password2': PASSWORD},
    )

    assert response.status_code == 302
    user = User.objects.get(email='new@example.com')
    change_url = reverse('admin:accounts_user_change', args=[user.pk])
    assert admin_client.get(change_url).status_code == 200

    group = Group.objects.get(name=roles.WAREHOUSE_KEEPER)
    response = admin_client.post(
        change_url,
        {'email': user.email, 'first_name': '', 'last_name': '', 'is_active': 'on', 'groups': [group.pk]},
    )

    assert response.status_code == 302
    assert User.objects.get(pk=user.pk).is_staff
    assert admin_client.get(reverse('admin:accounts_user_changelist'), {'q': 'new'}).status_code == 200


def test_customer_admin_pages_open(admin_client):
    assert admin_client.get(reverse('admin:customers_customer_changelist'), {'q': 'x'}).status_code == 200
    assert admin_client.get(reverse('admin:customers_customer_add')).status_code == 200
