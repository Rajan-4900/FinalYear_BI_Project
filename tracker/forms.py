from django import forms
from .models import ContactMessage

class ContactForm(forms.ModelForm):
    # Spam trap: hidden from people, filled in by bots (see views.contact_us).
    leave_blank = forms.CharField(required=False, widget=forms.TextInput(attrs={'tabindex': '-1', 'autocomplete': 'off'}))

    class Meta:
        model = ContactMessage
        fields = ['name', 'email', 'subject', 'message']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control biz-input', 'placeholder': 'Your Name'}),
            'email': forms.EmailInput(attrs={'class': 'form-control biz-input', 'placeholder': 'Your Email'}),
            'subject': forms.TextInput(attrs={'class': 'form-control biz-input', 'placeholder': 'Subject'}),
            'message': forms.Textarea(attrs={'class': 'form-control biz-input', 'placeholder': 'Your Message', 'rows': 5}),
        }
