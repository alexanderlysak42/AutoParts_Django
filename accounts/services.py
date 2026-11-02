from django.contrib.auth.models import Group, Permission
from django.urls import reverse

from .roles import ROLE_PERMISSIONS, STAFF_ROLES


def sync_roles():
    for role, model_permissions in ROLE_PERMISSIONS.items():
        group, _ = Group.objects.get_or_create(name=role)
        permissions = []
        for model_label, actions in model_permissions.items():
            app_label, model = model_label.split('.')
            for action in actions:
                permissions.append(
                    Permission.objects.get(content_type__app_label=app_label, codename=f'{action}_{model}')
                )
        group.permissions.set(permissions)


def sync_staff_flag(user):
    is_staff = user.is_superuser or user.groups.filter(name__in=STAFF_ROLES).exists()
    if user.is_staff != is_staff:
        user.is_staff = is_staff
        user.save(update_fields=['is_staff'])


def get_home_url(user):
    if user.is_staff:
        return reverse('admin:index')
    return reverse('cabinet')
