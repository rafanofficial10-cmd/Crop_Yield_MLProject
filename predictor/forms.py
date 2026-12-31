from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .ml_service import get_crop_choices, get_district_choices

User = get_user_model()


class RegisterForm(UserCreationForm):
    email = forms.EmailField(
        required=True,
        widget=forms.EmailInput(
            attrs={
                "class": "form-input",
                "placeholder": "you@example.com",
                "autocomplete": "email",
            }
        ),
    )

    class Meta:
        model = User
        fields = ("username", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {
                "class": "form-input",
                "placeholder": "Choose a username",
                "autocomplete": "username",
            }
        )
        self.fields["password1"].widget.attrs.update(
            {
                "class": "form-input",
                "placeholder": "Create a password",
                "autocomplete": "new-password",
            }
        )
        self.fields["password2"].widget.attrs.update(
            {
                "class": "form-input",
                "placeholder": "Confirm your password",
                "autocomplete": "new-password",
            }
        )

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


class LoginForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {
                "class": "form-input",
                "placeholder": "Enter your username",
                "autocomplete": "username",
            }
        )
        self.fields["password"].widget.attrs.update(
            {
                "class": "form-input",
                "placeholder": "Enter your password",
                "autocomplete": "current-password",
            }
        )


class PredictionForm(forms.Form):
    year = forms.IntegerField(
        label="Year",
        min_value=1900,
        max_value=2100,
        initial=2020,
        help_text="Training data spans 1952 – 2023.",
        widget=forms.NumberInput(
            attrs={
                "class": "form-input",
                "placeholder": "e.g. 2020",
                "step": "1",
            }
        ),
    )
    district = forms.TypedChoiceField(
        label="District",
        coerce=int,
        help_text="Select district code (0 – 13). Labels can be customized in label_mappings.json.",
        widget=forms.Select(attrs={"class": "form-input"}),
    )
    crop = forms.TypedChoiceField(
        label="Crop",
        coerce=int,
        help_text="Select crop code (0 – 21). Labels can be customized in label_mappings.json.",
        widget=forms.Select(attrs={"class": "form-input"}),
    )
    area = forms.FloatField(
        label="Area",
        min_value=0.01,
        help_text="Cultivated area (training range: 1 – 211,339+).",
        widget=forms.NumberInput(
            attrs={
                "class": "form-input",
                "placeholder": "e.g. 1000",
                "step": "any",
                "min": "0.01",
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["district"].choices = get_district_choices()
        self.fields["crop"].choices = get_crop_choices()
