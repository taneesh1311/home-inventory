from datetime import timedelta

from django import forms
from django.utils import timezone
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.forms import AuthenticationForm
from .models import Item, Purchase, PurchaseLine, Document, Relation, Event

ROLES = [("user", "User"), ("admin", "Admin")]
THROTTLE_WINDOW = timedelta(minutes=15)
THROTTLE_PER_USERNAME = 10
THROTTLE_PER_ADDRESS = 30


class SignInForm(AuthenticationForm):
    """Usernames are matched without regard to case, so a phone's automatic capital letter still signs in."""
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label_suffix", "")
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update({"autocapitalize": "none", "autocorrect": "off", "spellcheck": "false"})

    def clean_username(self):
        typed = self.cleaned_data["username"].strip()
        match = get_user_model().objects.filter(username__iexact=typed).values_list("username", flat=True).first()
        return match or typed

    def clean(self):
        # Slow down password guessing: after too many failures, stop checking passwords for a while.
        # Failures come from the activity log, so this survives restarts and covers every worker.
        from .audit import client_ip
        from .models import Activity
        recent = Activity.objects.filter(action="Sign-in failed", at__gte=timezone.now() - THROTTLE_WINDOW)
        username = self.cleaned_data.get("username", "")
        ip = client_ip(self.request) if self.request is not None else None
        if (username and recent.filter(who__iexact=username).count() >= THROTTLE_PER_USERNAME) or \
                (ip and recent.filter(ip=ip).count() >= THROTTLE_PER_ADDRESS):
            raise forms.ValidationError("Too many failed sign-ins. Wait 15 minutes, then try again.", code="throttled")
        return super().clean()


class PasswordFields(forms.Form):
    label_suffix = ""
    password1 = forms.CharField(label="Password", required=False, strip=False,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
                                help_text="At least 12 characters.")
    password2 = forms.CharField(label="Type it again", required=False, strip=False,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password_required = False

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if self.password_required and not p1:
            self.add_error("password1", "Enter a password.")
        elif p1 or p2:
            if p1 != p2:
                self.add_error("password2", "The two passwords don't match.")
            else:
                try:
                    password_validation.validate_password(p1, getattr(self, "user", None))
                except forms.ValidationError as error:
                    self.add_error("password1", error)
        return data


class PersonForm(PasswordFields):
    name = forms.CharField(label="Name", max_length=150, help_text="Shown in the activity log.")
    username = forms.CharField(label="Username", max_length=150, help_text="What they type to sign in.",
                               widget=forms.TextInput(attrs={"autocapitalize": "none", "autocorrect": "off", "spellcheck": "false"}))
    role = forms.ChoiceField(label="Role", choices=ROLES, initial="user", widget=forms.RadioSelect,
                             help_text="Admins can add people and read the activity log.")
    field_order = ["name", "username", "role", "password1", "password2"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password1"].help_text = "At least 12 characters. Leave blank and set it later if you prefer."

    def clean_username(self):
        username = self.cleaned_data["username"].strip().lower()
        if not username.replace(".", "").replace("-", "").replace("_", "").isalnum():
            raise forms.ValidationError("Use letters and numbers only (dots, dashes and underscores are fine).")
        if get_user_model().objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Someone already has this username.")
        return username

    def clean(self):
        # Lets the password check refuse one that is just their name or username.
        self.user = get_user_model()(username=self.cleaned_data.get("username", ""), first_name=self.cleaned_data.get("name", ""))
        return super().clean()


class NewPasswordForm(PasswordFields):
    password_required = True

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        self.fields["password1"].label = "New password"

class ItemForm(forms.ModelForm):
    room = forms.CharField(required=False,max_length=240,label="Where is it?",widget=forms.TextInput(attrs={"list":"known-rooms","placeholder":"e.g. Garage / Tool drawer"}))
    photo_upload = forms.FileField(required=False, label="Photo (optional)", widget=forms.FileInput(attrs={"accept":"image/jpeg,image/png,image/heic,image/heif"}))
    collections = forms.CharField(required=False,max_length=400,label="Groups",help_text="Separate groups with commas.")
    class Meta:
        model=Item
        labels={"name":"Item name", "serial":"Serial number", "warranty_end":"Warranty ends", "cost":"Cost",
                "service_due":"Next service", "service_interval":"Days between services",
                "service_notice":"Reminder (days before service)"}
        # What a lookup needs, plus notes and maintenance. Status and warranty extras stay on the record untouched.
        fields=["name","category","manufacturer","model","serial","warranty_end","cost","currency","notes",
                "service_due","service_interval","service_notice"]
        widgets={"warranty_end":forms.DateInput(attrs={"type":"date"}),
                 "cost":forms.NumberInput(attrs={"step":"0.01","min":"0","inputmode":"decimal","placeholder":"0.00"}),
                 "currency":forms.Select(attrs={"aria-label":"Currency"}),"service_due":forms.DateInput(attrs={"type":"date"}),
                 "notes":forms.Textarea(attrs={"rows":4})}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields["currency"].required=False  # a form without the picker keeps the item's currency (GBP by default)
    def clean_currency(self):
        return self.cleaned_data.get("currency") or (self.instance.currency if self.instance.pk else "GBP")
    def clean_collections(self):
        s=self.cleaned_data["collections"]
        if any(len(n.strip())>100 for n in s.split(",")):
            raise forms.ValidationError("Group names must be under 101 characters.")
        return s

class PurchaseForm(forms.ModelForm):
    class Meta:
        model=Purchase
        exclude=["invoice"]
        widgets={"date":forms.DateInput(attrs={"type":"date"})}
    def clean_currency(self):
        value=self.cleaned_data["currency"].upper()
        if len(value)!=3 or not value.isascii() or not value.isalpha():
            raise forms.ValidationError("Enter a three-letter currency code.")
        return value

class LineForm(forms.ModelForm):
    qty=forms.IntegerField(min_value=1,max_value=99,initial=1)
    class Meta:
        model=PurchaseLine
        fields=["name","qty","unit_price","tracked"]

Lines=forms.formset_factory(LineForm,extra=1,max_num=150,validate_max=True)
class ServiceForm(forms.ModelForm):
    class Meta:
        model=Event
        fields=["date","description","cost","document"]
        widgets={"date":forms.DateInput(attrs={"type":"date"})}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        # Item photos are kept out of the document library, so they are not offered here either.
        self.fields["document"].queryset=Document.objects.exclude(kind="Photo")

class RelationForm(forms.ModelForm):
    class Meta:
        model=Relation
        fields=["kind","target"]

class UploadForm(forms.Form):
    name=forms.CharField(max_length=255,required=False,label="Document title")
    kind=forms.ChoiceField(choices=[k for k in Document.KINDS if k[0]!="Photo"])


class OnboardingForm(PersonForm):
    """First visit to a new hub: create the owner (super admin) account and name the house."""
    house = forms.CharField(label="House or family name", max_length=40,
                            help_text="Shown in the app, e.g. \"The Smiths\". Logo and colours can be changed later.")
    field_order = ["house", "name", "username", "password1", "password2"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        del self.fields["role"]
        self.password_required = True
        self.fields["name"].help_text = "Your first name."
        self.fields["password1"].help_text = "At least 12 characters. You'll use this on your phone too."
