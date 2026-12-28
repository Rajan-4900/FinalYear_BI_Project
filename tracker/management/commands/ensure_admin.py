import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Create or update the /admin/ account from ADMIN_EMAIL and ADMIN_PASSWORD. Safe to run on every deploy.'

    def handle(self, *args, **options):
        email = os.environ.get('ADMIN_EMAIL', '').strip()
        password = os.environ.get('ADMIN_PASSWORD', '')
        if not email or not password:
            self.stdout.write('ADMIN_EMAIL / ADMIN_PASSWORD not set: admin account left unchanged.')
            return
        try:
            validate_password(password)
        except ValidationError as error:
            raise CommandError('ADMIN_PASSWORD rejected: ' + ' '.join(error.messages))

        User = get_user_model()
        user = User.objects.filter(username=email).first() or User(username=email)
        user.email = email
        user.is_staff = user.is_superuser = user.is_active = True
        # Re-hashing an unchanged password would sign the admin out on every restart.
        if not user.password or not user.check_password(password):
            user.set_password(password)
        user.save()
        self.stdout.write('Admin account ready.')
