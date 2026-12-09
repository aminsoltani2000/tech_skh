from django.test import TestCase

from .models import Organization, OrganizationKind, SectionType


class OrganizationTests(TestCase):
    def test_default_sections_created_per_kind(self):
        sec = Organization.objects.create(name="شیمی", kind=OrganizationKind.SECRETARIAT)
        qg = Organization.objects.create(name="درس‌پژوهی", kind=OrganizationKind.QUALITY_GROUP)
        self.assertNotIn(SectionType.REPORTS, set(sec.sections.values_list("section_type", flat=True)))
        self.assertIn(SectionType.REPORTS, set(qg.sections.values_list("section_type", flat=True)))
        sec.ensure_default_sections()  # idempotent
        self.assertEqual(sec.sections.count(), 5)
