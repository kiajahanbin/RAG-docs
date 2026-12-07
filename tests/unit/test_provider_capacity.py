from datetime import timedelta
from email.utils import format_datetime
from types import SimpleNamespace
from unittest.mock import patch
from django.test import SimpleTestCase
from django.utils import timezone
from app.chat.capacity import retry_deadline


class RetryDeadlineTests(SimpleTestCase):
    def test_seconds_date_invalid_and_bounds(self):
        now=timezone.now()
        cases=[('90',90),('garbage',60),('',60),('NaN',60),('-5',1),('999999',3600),
               (format_datetime((now+timedelta(seconds=120)).replace(microsecond=0)),119)]
        with patch('app.chat.capacity.timezone.now',return_value=now):
            for header,expected in cases:
                with self.subTest(header=header):
                    seconds=(retry_deadline(SimpleNamespace(headers={'retry-after':header}))-now).total_seconds()
                    self.assertAlmostEqual(seconds,expected,delta=1)
