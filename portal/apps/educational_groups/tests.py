from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.curriculum.models import Stage
from apps.people.models import Person

from .models import Group, GroupMember, MemberRole


class GroupTests(TestCase):
    def setUp(self):
        self.g = Group.objects.create(name="ریاضی", stage=Stage.objects.create(name="متوسطه دوم"))
        self.p1 = Person.objects.create(first_name="الف", last_name="ب")
        self.p2 = Person.objects.create(first_name="ج", last_name="د")

    def test_only_one_active_head(self):
        GroupMember.objects.create(group=self.g, person=self.p1, role=MemberRole.HEAD)
        with self.assertRaises(IntegrityError), transaction.atomic():
            GroupMember.objects.create(group=self.g, person=self.p2, role=MemberRole.HEAD)
        self.assertEqual(self.g.head, self.p1)

    def test_member_count(self):
        GroupMember.objects.create(group=self.g, person=self.p1)
        GroupMember.objects.create(group=self.g, person=self.p2, is_active=False)
        self.assertEqual(Group.objects.with_member_count().get().member_count, 1)
