from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _


class Customer(models.Model):
    class Type(models.TextChoices):
        PERSON = 'person', _('Individual')
        COMPANY = 'company', _('Company')

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, verbose_name=_('user'))
    type = models.CharField(_('Type'), max_length=10, choices=Type)
    company_name = models.CharField(_('Company Name'), max_length=255, blank=True)
    edrpou = models.CharField(_('Edrpou'), max_length=8, blank=True, validators=[RegexValidator(r'^\d{8}$', 'The EDRPOU code must contain 8 digits.')])
    contact_person = models.CharField(_('Contact person'), max_length=255, blank=True)

    class Meta:
        verbose_name = _('Customer')
        verbose_name_plural = _('Customers')
        constraints = [
            models.UniqueConstraint(fields=['edrpou'], condition=~Q(edrpou=''), name='customers_edrpou_unique'),
            models.CheckConstraint(
                condition=Q(type='person', company_name='', edrpou='', contact_person='')
                          | (Q(type='company', edrpou__regex=r'^\d{8}$') & ~Q(company_name='') & ~Q(contact_person='')),
                name='customers_type_fields_valid',
            ),
        ]

    def __str__(self):
        return self.company_name or self.user.email
