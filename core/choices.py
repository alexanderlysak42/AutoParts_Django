from django.db import models
from django.utils.translation import gettext_lazy as _


class PaymentMethod(models.TextChoices):
    ONLINE = 'online', _('Online by card')
    ON_DELIVERY = 'on_delivery', _('On delivery')
    DEFERRED = 'deferred', _('Deferred payment')


class DeliveryMethod(models.TextChoices):
    PICKUP = 'pickup', _('Pickup')
    COURIER = 'courier', _('Delivery service')


class ReturnReason(models.TextChoices):
    DEFECT = 'defect', _('Defect')
    WRONG_PART = 'wrong_part', _('Wrong part')
    NOT_NEEDED = 'not_needed', _('No longer needed')
    OTHER = 'other', _('Other')
