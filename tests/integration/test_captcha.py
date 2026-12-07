from unittest.mock import patch
from django.test import Client, TestCase
from django.urls import reverse
from django.contrib.auth import get_user_model
from app.core.models import Challenge


class CaptchaTests(TestCase):
    def test_image_private_refresh_invalidates_and_no_answer_in_html(self):
        with patch('app.accounts.captcha.new_answer', return_value='AB3D7K'):
            response = self.client.get(reverse('login'))
        identifier = response.context['challenge_id']
        url = response.context['challenge_image']
        self.assertNotContains(response, 'AB3D7K')
        image = self.client.get(url)
        self.assertEqual(image['Content-Type'], 'image/png')
        self.assertTrue(image.content.startswith(b'\x89PNG'))
        self.assertIn('no-store', image['Cache-Control'])
        self.assertEqual(Client().get(url).status_code, 404)
        refreshed = self.client.post(reverse('captcha-refresh'))
        self.assertEqual(refreshed.status_code, 200)
        self.assertNotEqual(str(identifier), refreshed.json()['id'])
        self.assertFalse(Challenge.objects.filter(pk=identifier).exists())
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_refresh_requires_post_csrf_and_rate_limit(self):
        self.assertEqual(self.client.get(reverse('captcha-refresh')).status_code, 405)
        self.assertEqual(Client(enforce_csrf_checks=True).post(reverse('captcha-refresh')).status_code, 403)
        with patch('app.accounts.security.attempt_allowed', return_value=False):
            self.assertEqual(self.client.post(reverse('captcha-refresh')).status_code, 429)

    def test_first_login_requires_captcha_and_accepts_correct_answer(self):
        get_user_model().objects.create_user('captcha-user', password='Long-password-83!')
        with patch('app.accounts.captcha.new_answer', return_value='AB3D7K'):
            page = self.client.get(reverse('login'))
            failed = self.client.post(reverse('login'), {
                'username':'captcha-user', 'password':'Long-password-83!',
                'challenge_id':page.context['challenge_id'], 'challenge_answer':'WRONG1'})
            self.assertNotIn('_auth_user_id', self.client.session)
            success = self.client.post(reverse('login'), {
                'username':'captcha-user', 'password':'Long-password-83!',
                'challenge_id':failed.context['challenge_id'], 'challenge_answer':'ab3d7k'})
        self.assertEqual(success.status_code, 302)
        self.assertIn('_auth_user_id', self.client.session)
