from unittest import mock

import pytest
from django.db import transaction

from core.notifications import muted, notify_customer

pytestmark = pytest.mark.django_db


def test_email_waits_for_commit(person, mailoutbox, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        notify_customer(person, 'order_confirmed', {'order': mock.Mock(number='З-000001', total='10.00')})

    assert len(mailoutbox) == 1


def test_rollback_sends_nothing(person, mailoutbox, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        with pytest.raises(RuntimeError):
            with transaction.atomic():
                notify_customer(person, 'order_confirmed', {'order': mock.Mock(number='З-1', total='1')})
                raise RuntimeError

    assert mailoutbox == []


def test_send_error_is_logged(person, django_capture_on_commit_callbacks, caplog):
    with mock.patch('core.notifications.send_mail', side_effect=OSError('SMTP down')):
        with django_capture_on_commit_callbacks(execute=True):
            notify_customer(person, 'order_confirmed', {'order': mock.Mock(number='З-1', total='1')})

    assert 'failed' in caplog.text


def test_muted(person, mailoutbox, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True), muted():
        notify_customer(person, 'order_confirmed', {'order': mock.Mock(number='З-1', total='1')})

    assert mailoutbox == []
