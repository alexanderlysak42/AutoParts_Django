import logging
from contextlib import contextmanager
from contextvars import ContextVar

from django.core.mail import send_mail
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import translation

logger = logging.getLogger(__name__)
muted_flag = ContextVar('notifications_muted', default=False)


@contextmanager
def muted():
    token = muted_flag.set(True)
    try:
        yield
    finally:
        muted_flag.reset(token)


def send_customer_email(email, template, context):
    try:
        subject, _separator, body = render_to_string(f'emails/{template}.txt', context).strip().partition('\n')
        send_mail(subject.strip(), body.strip(), None, [email])
    except Exception:
        logger.exception('Customer notification %s to %s failed', template, email)


def notify_customer(customer, template, context):
    email = customer.user.email
    if not email or muted_flag.get():
        return
    language = translation.get_language()
    context = {**context, 'customer': customer}

    def send():
        with translation.override(language):
            send_customer_email(email, template, context)

    transaction.on_commit(send)
