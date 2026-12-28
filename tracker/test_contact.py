import os
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import authenticate, get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from crowd_heatmap_project.database import database_config
from tracker.models import ContactMessage

SUPABASE = 'postgresql://postgres.abc:p%40ss@aws-0-ap-south-1.pooler.supabase.com:{port}/postgres'
VALID = {'name': 'Asha', 'email': 'asha@example.com', 'subject': 'Hello & welcome?', 'message': 'Line 1\nLine 2'}


class DatabaseConfigTests(SimpleTestCase):
    def config(self, url, testing=False):
        return database_config(url, Path('/app'), testing=testing)

    def test_sqlite_without_a_real_url(self):
        placeholder = 'postgresql://postgres.your-project-ref:your-db-password@x.pooler.supabase.com:6543/postgres'
        for url in ('', '   ', None, placeholder):
            self.assertEqual(self.config(url)['ENGINE'], 'django.db.backends.sqlite3')

    def test_tests_never_use_the_live_database(self):
        self.assertEqual(self.config(SUPABASE.format(port=5432), testing=True)['ENGINE'], 'django.db.backends.sqlite3')

    def test_supabase_url(self):
        config = self.config(SUPABASE.format(port=5432))
        self.assertEqual(config['ENGINE'], 'django.db.backends.postgresql')
        self.assertEqual((config['USER'], config['PASSWORD'], config['PORT']), ('postgres.abc', 'p@ss', 5432))
        self.assertEqual(config['OPTIONS']['sslmode'], 'require')

    def test_transaction_pooler_is_switched_to_session_mode(self):
        self.assertEqual(self.config(SUPABASE.format(port=6543))['PORT'], 5432)


class EnsureAdminTests(TestCase):
    def run_command(self, email='', password=''):
        out = StringIO()
        with patch.dict(os.environ, {'ADMIN_EMAIL': email, 'ADMIN_PASSWORD': password}):
            call_command('ensure_admin', stdout=out)
        return out.getvalue()

    def test_does_nothing_when_unset(self):
        self.run_command()
        self.assertFalse(get_user_model().objects.exists())

    def test_creates_then_updates_one_admin_without_printing_the_password(self):
        self.assertNotIn('long-Secret-91', self.run_command('boss@example.com', 'long-Secret-91'))
        self.run_command('boss@example.com', 'other-Secret-92')
        user = get_user_model().objects.get()
        self.assertTrue(user.is_staff and user.is_superuser and user.is_active)
        self.assertEqual(authenticate(username='boss@example.com', password='other-Secret-92'), user)

    def test_same_password_keeps_the_admin_signed_in(self):
        self.run_command('boss@example.com', 'long-Secret-91')
        before = get_user_model().objects.get().password
        self.run_command('boss@example.com', 'long-Secret-91')
        self.assertEqual(get_user_model().objects.get().password, before)

    def test_rejects_a_weak_password(self):
        with self.assertRaises(CommandError):
            self.run_command('boss@example.com', '12345')


class ContactPageTests(TestCase):
    url = '/contact/'

    def test_message_is_saved_unread(self):
        response = self.client.post(self.url, VALID, follow=True)
        self.assertContains(response, 'Your message has been sent successfully!')
        self.assertFalse(ContactMessage.objects.get(name='Asha').is_read)

    def test_spam_trap_saves_nothing_but_looks_the_same(self):
        response = self.client.post(self.url, {**VALID, 'leave_blank': 'http://spam'}, follow=True)
        self.assertContains(response, 'Your message has been sent successfully!')
        self.assertFalse(ContactMessage.objects.exists())

    def test_database_outage_keeps_the_typed_message(self):
        with patch.object(ContactMessage, 'save', side_effect=OperationalError('down')), self.assertLogs('tracker.views', 'ERROR'):
            response = self.client.post(self.url, VALID)
        self.assertEqual(response.status_code, 503)
        self.assertContains(response, 'could not be sent', status_code=503)
        self.assertContains(response, 'Line 2', status_code=503)


class ContactAdminTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser('boss', 'boss@example.com', 'x'))
        self.old = ContactMessage.objects.create(**{**VALID, 'name': 'Older'})
        self.new = ContactMessage.objects.create(**{**VALID, 'name': 'Newer'})
        self.list_url = reverse('admin:tracker_contactmessage_changelist')

    def test_newest_first(self):
        html = self.client.get(self.list_url).content.decode()
        self.assertLess(html.index('Newer'), html.index('Older'))

    def test_mark_read_and_unread(self):
        for action, expected in (('mark_read', True), ('mark_unread', False)):
            self.client.post(self.list_url, {'action': action, '_selected_action': [self.old.pk]})
            self.old.refresh_from_db()
            self.assertIs(self.old.is_read, expected)

    def test_visitor_text_is_read_only_and_reply_link_is_escaped(self):
        url = reverse('admin:tracker_contactmessage_change', args=[self.old.pk])
        self.assertContains(self.client.get(url), 'mailto:asha%40example.com?subject=Re%3A%20Hello%20%26%20welcome%3F')
        self.client.post(url, {'message': 'changed', 'is_read': 'on'})
        self.old.refresh_from_db()
        self.assertEqual(self.old.message, VALID['message'])
        self.assertTrue(self.old.is_read)

    def test_messages_cannot_be_added_by_hand(self):
        self.assertEqual(self.client.get(reverse('admin:tracker_contactmessage_add')).status_code, 403)
