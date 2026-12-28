"""
"User requests" page: contact messages and startup inquiries, for the site admin only.

The admin signs in with a normal site account (Supabase). Access is decided here, on every
request: the token must verify with Supabase and its *confirmed* e-mail must be ADMIN_EMAIL.
Nothing the browser says about being an admin is trusted, and with ADMIN_EMAIL unset nobody is.
"""
import json
import logging
from functools import wraps

import requests
from django.conf import settings
from django.db import DatabaseError
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from business_intelligence.models import BusinessUser
from .models import ContactMessage

logger = logging.getLogger(__name__)
LIMIT = 200


def _error(status, message):
    return JsonResponse({'success': False, 'error': message}, status=status)


def admin_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        header = request.headers.get('Authorization', '')
        token = header[7:].strip() if header.startswith('Bearer ') else ''
        if not 20 <= len(token) <= 4096:
            return _error(401, 'Sign in required.')
        try:
            response = requests.get(f'{settings.SUPABASE_URL}/auth/v1/user', timeout=6,
                                    headers={'apikey': settings.SUPABASE_ANON_KEY, 'Authorization': f'Bearer {token}'})
            user = response.json() if response.ok else {}
        except (requests.RequestException, ValueError):
            logger.warning('Admin check: Supabase unreachable')
            return _error(503, 'Sign-in service unavailable. Please try again.')
        if response.status_code >= 500 or response.status_code == 429:
            return _error(503, 'Sign-in service unavailable. Please try again.')
        if not response.ok or not isinstance(user, dict):
            return _error(401, 'Your session has expired. Please sign in again.')
        email = str(user.get('email') or '').strip().lower()
        if not settings.ADMIN_EMAIL or email != settings.ADMIN_EMAIL or not user.get('email_confirmed_at'):
            return _error(403, 'This account does not have admin access.')
        try:
            return view(request, *args, **kwargs)
        except DatabaseError:
            logger.exception('User requests: database error')
            return _error(503, 'The database is unavailable. Please try again in a few minutes.')
    return wrapper


def requests_page(request):
    """Empty shell; the data comes from requests_list() after the admin check."""
    return render(request, 'heatmap_app/user_requests.html')


@never_cache
@require_GET
@admin_required
def requests_list(request):
    messages = ContactMessage.objects.order_by('-created_at', '-pk')
    inquiries = BusinessUser.objects.order_by('-created_at', '-pk')
    return JsonResponse({
        'success': True,
        'unread': messages.filter(is_read=False).count(),
        'message_total': messages.count(),
        'inquiry_total': inquiries.count(),
        'messages': list(messages.values('id', 'name', 'email', 'subject', 'message', 'created_at', 'is_read')[:LIMIT]),
        'inquiries': list(inquiries.values('id', 'name', 'email', 'phone', 'business_type', 'crowd_intensity',
                                           'latitude', 'longitude', 'created_at')[:LIMIT]),
    })


@csrf_exempt   # authenticated by the Bearer token, never by cookies
@never_cache
@require_POST
@admin_required
def message_read(request, message_id):
    try:
        is_read = json.loads(request.body)['is_read']
    except (ValueError, KeyError, TypeError):
        is_read = None
    if not isinstance(is_read, bool):
        return _error(400, 'is_read must be true or false.')
    if not ContactMessage.objects.filter(pk=message_id).update(is_read=is_read):
        return _error(404, 'Message not found.')
    return JsonResponse({'success': True, 'is_read': is_read})
