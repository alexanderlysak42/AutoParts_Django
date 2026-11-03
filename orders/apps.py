from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class OrdersConfig(AppConfig):
    name = 'orders'
    verbose_name = _('Orders')

    def ready(self):
        from django.contrib.auth.signals import user_logged_in

        from .cart import merge_session_cart

        user_logged_in.connect(merge_session_cart, dispatch_uid='orders_merge_session_cart')
