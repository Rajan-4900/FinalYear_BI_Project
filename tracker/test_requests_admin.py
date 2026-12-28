from unittest.mock import Mock, patch

import requests
from django.db import OperationalError
from django.test import TestCase, override_settings

from business_intelligence.models import BusinessUser
from tracker.models import ContactMessage

LIST = '/api/user-requests/'
TOKEN = 'Bearer ' + 't' * 40
CONFIRMED = '2026-12-28T00:00:00Z'


def supabase(status=200, **user):
    return patch('tracker.requests_admin.requests.get',
                 return_value=Mock(ok=status < 400, status_code=status, json=lambda: user))


@override_settings(ADMIN_EMAIL='boss@example.com')
class UserRequestsTests(TestCase):
    def setUp(self):
        self.message = ContactMessage.objects.create(name='Asha', email='a@example.com', subject='Hi', message='Private text')
        BusinessUser.objects.create(name='Ravi', email='r@example.com', phone='99', business_type='Cafe', crowd_intensity='high')
        self.read_url = f'{LIST}messages/{self.message.pk}/read/'

    def get(self, **user):
        with supabase(**user):
            return self.client.get(LIST, headers={'Authorization': TOKEN})

    def refused(self, response, status):
        self.assertEqual(response.status_code, status)
        self.assertNotContains(response, 'Private text', status_code=status)

    def test_admin_sees_both_kinds_of_request(self):
        data = self.get(email='Boss@Example.com', email_confirmed_at=CONFIRMED).json()
        self.assertEqual((data['unread'], data['message_total'], data['inquiry_total']), (1, 1, 1))
        self.assertEqual(data['messages'][0]['message'], 'Private text')
        self.assertEqual(data['inquiries'][0]['phone'], '99')

    def test_no_token_never_reaches_supabase(self):
        with supabase() as call:
            self.refused(self.client.get(LIST), 401)
        call.assert_not_called()

    def test_other_accounts_are_refused(self):
        self.refused(self.get(email='user@example.com', email_confirmed_at=CONFIRMED), 403)

    def test_claims_the_user_can_edit_are_ignored(self):
        self.refused(self.get(email='user@example.com', email_confirmed_at=CONFIRMED,
                              user_metadata={'email': 'boss@example.com', 'is_admin': True}), 403)

    def test_unconfirmed_admin_email_is_refused(self):
        self.refused(self.get(email='boss@example.com', email_confirmed_at=None), 403)

    def test_nobody_is_admin_when_unset(self):
        with override_settings(ADMIN_EMAIL=''):
            self.refused(self.get(email='', email_confirmed_at=CONFIRMED), 403)

    def test_expired_token_and_outages(self):
        self.refused(self.get(status=401), 401)
        self.refused(self.get(status=500), 503)
        with patch('tracker.requests_admin.requests.get', side_effect=requests.ConnectionError):
            self.refused(self.client.get(LIST, headers={'Authorization': TOKEN}), 503)
        with patch.object(ContactMessage.objects, 'order_by', side_effect=OperationalError), self.assertLogs('tracker', 'ERROR'):
            self.refused(self.get(email='boss@example.com', email_confirmed_at=CONFIRMED), 503)

    def mark(self, body, email='boss@example.com', url=None):
        with supabase(email=email, email_confirmed_at=CONFIRMED):
            return self.client.post(url or self.read_url, body, content_type='application/json', headers={'Authorization': TOKEN})

    def test_mark_read(self):
        self.assertEqual(self.mark({'is_read': True}, email='user@example.com').status_code, 403)
        self.message.refresh_from_db()
        self.assertFalse(self.message.is_read)
        self.assertEqual(self.mark({'is_read': True}).status_code, 200)
        self.message.refresh_from_db()
        self.assertTrue(self.message.is_read)
        self.assertEqual(self.mark({'is_read': 'yes'}).status_code, 400)
        self.assertEqual(self.mark([1]).status_code, 400)
        self.assertEqual(self.mark({'is_read': True}, url=f'{LIST}messages/99999/read/').status_code, 404)

    def test_pages(self):
        page = self.client.get('/user-requests/')
        self.assertContains(page, 'Checking your access')
        self.assertNotContains(page, 'Private text')
        self.assertContains(self.client.get('/login/'), '/login/?next=/user-requests/')
        admin_login = self.client.get('/login/?next=/user-requests/')
        self.assertContains(admin_login, 'Sign In as Admin')
        self.assertNotContains(admin_login, 'boss@example.com')
