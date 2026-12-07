from django.test import TestCase
from django.urls import reverse
from tests.integration.test_vertical_slice import VerticalSliceFixtures

class ProfileTests(VerticalSliceFixtures,TestCase):
    def test_profile_is_private_and_updates_only_own_display_name(self):
        url=reverse('profile')
        self.assertEqual(self.client.get(url).status_code,302)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(url).status_code,200)
        original_email=self.owner.email
        other_name=self.reader.first_name
        response=self.client.post(url,{'first_name':'New name','last_name':'Surname','user_id':self.reader.pk,
            'email':'changed@example.test','is_superuser':'true'})
        self.assertEqual(response.status_code,302)
        self.owner.refresh_from_db();self.reader.refresh_from_db()
        self.assertEqual(self.owner.first_name,'New name')
        self.assertEqual(self.owner.email,original_email)
        self.assertEqual(self.reader.first_name,other_name)

    def test_profile_validates_name_length(self):
        self.client.force_login(self.owner)
        response=self.client.post(reverse('profile'),{'first_name':'x'*151,'last_name':''})
        self.assertEqual(response.status_code,200)
        self.assertTrue(response.context['form'].errors)

    def test_username_links_to_profile(self):
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(reverse('profile')),reverse('profile'))
