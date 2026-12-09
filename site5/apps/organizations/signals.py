from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Organization


@receiver(post_save, sender=Organization)
def create_default_sections(sender, instance, created, **kwargs):
    if created:
        instance.ensure_default_sections()
