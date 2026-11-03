import pytest
from django.contrib import admin
from django.urls import reverse

from core.admin import ModelAdmin


def test_all_admins_use_project_base():
    models = [model for model in admin.site._registry]
    assert models
    for model in models:
        assert isinstance(admin.site._registry[model], ModelAdmin), model


@pytest.mark.django_db
def test_changelist_is_paginated(admin_client, django_user_model):
    django_user_model.objects.bulk_create(django_user_model(email=f'user{number}@example.com') for number in range(30))

    response = admin_client.get(reverse('admin:accounts_user_changelist'))

    assert len(response.context['cl'].result_list) == 25
    assert response.context['cl'].paginator.num_pages == 2
