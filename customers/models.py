from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from core.models import money_field
from core.validators import normalize_phone, phone_validator


class Customer(models.Model):
    class Type(models.TextChoices):
        PERSON = 'person', _('Individual')
        COMPANY = 'company', _('Company')

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, verbose_name=_('user'))
    type = models.CharField(_('Type'), max_length=10, choices=Type)
    company_name = models.CharField(_('Company name'), max_length=255, blank=True)
    edrpou = models.CharField(
        _('EDRPOU'),
        max_length=8,
        blank=True,
        validators=[RegexValidator(r'^\d{8}$', _('The EDRPOU code must contain 8 digits.'))],
    )
    contact_person = models.CharField(_('Contact person'), max_length=255, blank=True)
    phone = models.CharField(_('phone'), max_length=20, blank=True, validators=[phone_validator])
    delivery_address = models.TextField(_('delivery address'), blank=True)
    middle_name = models.CharField(_('middle name'), max_length=150, blank=True)
    price_group = models.ForeignKey(
        'pricing.PriceGroup',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='customers',
        verbose_name=_('price group'),
    )
    credit_limit = money_field(_('credit limit'), default=0)
    payment_delay_days = models.PositiveIntegerField(_('payment delay, days'), default=0)

    class Meta:
        verbose_name = _('Customer')
        verbose_name_plural = _('Customers')
        permissions = [('manage_credit_customer', _('Can manage customer credit terms'))]
        constraints = [
            models.UniqueConstraint(fields=['edrpou'], condition=~Q(edrpou=''), name='customers_edrpou_unique'),
            models.CheckConstraint(
                condition=Q(type='person', company_name='', edrpou='', contact_person='')
                | (Q(type='company', edrpou__regex=r'^\d{8}$') & ~Q(company_name='') & ~Q(contact_person='')),
                name='customers_type_fields_valid',
            ),
            models.CheckConstraint(condition=Q(credit_limit__gte=0), name='customers_credit_limit_gte_0'),
            models.CheckConstraint(
                condition=Q(price_group__isnull=True) | Q(type='company'),
                name='customers_customer_price_group_company_only',
            ),
        ]

    def __str__(self):
        if self.type == self.Type.COMPANY:
            return self.company_name
        full_name = ' '.join(filter(None, [self.user.last_name, self.user.first_name, self.middle_name]))
        return full_name or self.user.email

    def clean(self):
        super().clean()
        self.phone = normalize_phone(self.phone)
        if self.type != self.Type.COMPANY and self.price_group_id:
            raise ValidationError({'price_group': _('A price group can only be assigned to a company.')})
