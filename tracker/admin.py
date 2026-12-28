from urllib.parse import quote

from django.contrib import admin
from django.utils.html import format_html

from .models import ContactMessage


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ['name', 'email', 'subject', 'created_at', 'is_read', 'reply']
    list_filter = ['is_read', 'created_at']
    search_fields = ['name', 'email', 'subject', 'message']
    ordering = ['-created_at', '-pk']
    actions = ['mark_read', 'mark_unread']
    fields = ['name', 'email', 'subject', 'message', 'created_at', 'reply', 'is_read']
    readonly_fields = ['name', 'email', 'subject', 'message', 'created_at', 'reply']

    def has_add_permission(self, request):
        return False

    @admin.display(description='Reply')
    def reply(self, obj):
        return format_html('<a href="mailto:{}?subject={}">Reply by email</a>',
                           quote(obj.email, safe=''), quote(f'Re: {obj.subject}', safe=''))

    @admin.action(description='Mark selected messages as read')
    def mark_read(self, request, queryset):
        self.message_user(request, f'{queryset.update(is_read=True)} message(s) marked as read.')

    @admin.action(description='Mark selected messages as unread')
    def mark_unread(self, request, queryset):
        self.message_user(request, f'{queryset.update(is_read=False)} message(s) marked as unread.')
