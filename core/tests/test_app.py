from django.apps import apps


def test_core_app_is_installed():
    assert apps.is_installed('core')
