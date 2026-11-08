from django.db import models
from django.utils.translation import gettext_lazy as _


class PaymentKind(models.TextChoices):
    ONLINE = 'online', _('Online by card')
    ON_DELIVERY = 'on_delivery', _('On delivery')
    DEFERRED = 'deferred', _('Deferred payment')


class DeliveryKind(models.TextChoices):
    PICKUP = 'pickup', _('Pickup')
    COURIER = 'courier', _('Delivery service')


class Badge(models.TextChoices):
    PRIMARY = 'primary', _('Blue')
    INFO = 'info', _('Light blue')
    SUCCESS = 'success', _('Green')
    WARNING = 'warning', _('Yellow')
    DANGER = 'danger', _('Red')
    SECONDARY = 'secondary', _('Grey')
