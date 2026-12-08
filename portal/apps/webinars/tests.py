from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from .models import Webinar, WebinarPhase


class WebinarPhaseTests(TestCase):
    def mk(self, start_delta, hours=2, **kw):
        s = timezone.now() + start_delta
        return Webinar.objects.create(title=f"w{start_delta}", starts_at=s, ends_at=s + timedelta(hours=hours), **kw)

    def test_phases(self):
        up = self.mk(timedelta(days=1))
        live = self.mk(timedelta(minutes=-10))
        done = self.mk(timedelta(days=-2))
        canc = self.mk(timedelta(days=1), is_canceled=True)
        self.assertEqual(up.phase, WebinarPhase.UPCOMING)
        self.assertEqual(live.phase, WebinarPhase.LIVE)
        self.assertEqual(done.phase, WebinarPhase.FINISHED)
        self.assertEqual(canc.phase, WebinarPhase.CANCELED)
        self.assertEqual(list(Webinar.objects.upcoming()), [up])
        self.assertEqual(list(Webinar.objects.live()), [live])
        self.assertEqual(list(Webinar.objects.finished()), [done])

    def test_end_must_be_after_start(self):
        now = timezone.now()
        w = Webinar(title="bad", starts_at=now, ends_at=now - timedelta(hours=1))
        with self.assertRaises(ValidationError):
            w.full_clean()
