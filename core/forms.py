# core/forms.py
from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import (
    Bill, BillItem, Customer, Vehicle, BillingStaffProfile, InventoryUsage,
    Supplier, InventoryItem
)

# core/forms.py
from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from .models import BillingStaffProfile, Customer, Bill, BillItem, InventoryUsage, Supplier, InventoryItem

class StaffSignupForm(UserCreationForm):
    # Non-model field for full name (we'll split into first_name/last_name on save)
    full_name = forms.CharField(
        required=True,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Full name',
            'autocomplete': 'name'
        }),
        label='Full name'
    )

    email = forms.EmailField(
        required=True,
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'you@example.com',
            'autocomplete': 'email',
            'type': 'email',
        })
    )

    phone = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': '+91 98765 43210',
            'inputmode': 'tel',
            # id will be generated as id_phone
        }),
        label='Phone'
    )

    class Meta:
        model = User
        fields = ('full_name', 'username', 'email', 'password1', 'password2')
        widgets = {
            'username': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Username',
                'autocomplete': 'username'
            }),
            'password1': forms.PasswordInput(attrs={
                'class': 'form-control',
                'placeholder': 'Password',
                'autocomplete': 'new-password'
            }),
            'password2': forms.PasswordInput(attrs={
                'class': 'form-control',
                'placeholder': 'Confirm password',
                'autocomplete': 'new-password'
            }),
        }
    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip()
        if not email:
            raise forms.ValidationError("Please enter an email address.")
        qs = User.objects.filter(email__iexact=email)
        # If this form is bound to an existing user instance, exclude that user from the uniqueness check
        if self.instance and getattr(self.instance, 'pk', None):
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            raise forms.ValidationError(
            "An account with this email already exists. Please use a different email."
        )
        return email


    def clean_phone(self):
        phone = (self.cleaned_data.get('phone') or '').strip()
        if not phone:
            return phone
        import re
        normalized = re.sub(r'[^0-9]', '', phone)
        if len(normalized) < 7 or len(normalized) > 15:
            raise forms.ValidationError('Enter a valid phone number (7–15 digits).')
        return phone

    def save(self, commit=True):
        # Save User with username/password; set first_name/last_name from full_name; create profile
        user = super().save(commit=False)
        user.email = self.cleaned_data.get('email') or ''

        # split full_name heuristically into first_name / last_name
        full_name = (self.cleaned_data.get('full_name') or '').strip()
        if full_name:
            parts = full_name.split()
            user.first_name = parts[0]
            user.last_name = ' '.join(parts[1:]) if len(parts) > 1 else ''

        if commit:
            user.save()

            # create or update profile
            phone = (self.cleaned_data.get('phone') or '').strip()
            BillingStaffProfile.objects.update_or_create(
                user=user,
                defaults={'phone': phone, 'approved': False}
            )

        return user


# ---------- Existing forms kept mostly unchanged ----------

class BillItemForm(forms.ModelForm):
    class Meta:
        model = BillItem
        fields = ['tyre_size', 'quantity', 'price', 'processed']
        widgets = {
            'price': forms.NumberInput(attrs={'step': '0.01', 'placeholder': 'leave empty to use tyre base price'}),
        }

BillItemFormSet = forms.inlineformset_factory(Bill, BillItem, form=BillItemForm, extra=1, can_delete=True)

class BillForm(forms.ModelForm):
    class Meta:
        model = Bill
        fields = ['customer', 'vehicle', 'remarks']

class CustomerForm(forms.ModelForm):
    class Meta:
        model = Customer
        fields = ['name', 'phone', 'email', 'address']

    def clean_phone(self):
        phone = (self.cleaned_data.get('phone') or '').strip()
        import re
        normalized = re.sub(r'[^0-9]', '', phone)
        if len(normalized) < 10 or len(normalized) > 15:
            raise forms.ValidationError('Enter a valid phone number (10-15 digits).')
        qs = Customer.objects.filter(phone=self.cleaned_data.get('phone')).exclude(
            pk=self.instance.pk if self.instance and self.instance.pk else None
        )
        if qs.exists():
            raise forms.ValidationError('A customer with this phone already exists.')
        return self.cleaned_data.get('phone')

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip()
        if not email:
            return email
        qs = Customer.objects.filter(email=email).exclude(
            pk=self.instance.pk if self.instance and self.instance.pk else None
        )
        if qs.exists():
            raise forms.ValidationError('A customer with this email already exists.')
        return email

class InventoryUsageForm(forms.ModelForm):
    class Meta:
        model = InventoryUsage
        fields = ['inventory_item', 'quantity_used']
        widgets = {
            'quantity_used': forms.NumberInput(attrs={'min': 0}),
        }

InventoryUsageFormSet = forms.inlineformset_factory(
    parent_model=Bill,
    model=InventoryUsage,
    form=InventoryUsageForm,
    extra=1,
    can_delete=False
)

class SupplierForm(forms.ModelForm):
    class Meta:
        model = Supplier
        fields = ['name', 'contact_number', 'address', 'email']

class InventoryItemForm(forms.ModelForm):
    class Meta:
        model = InventoryItem
        fields = ['name', 'quantity', 'reorder_level', 'supplier', 'unit_cost']
