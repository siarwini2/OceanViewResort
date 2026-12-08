# accounts/social_forms.py
from allauth.account.adapter import get_adapter as get_account_adapter
from allauth.account.fields import PasswordField
from allauth.account.utils import user_email, user_username
from allauth.socialaccount.forms import SignupForm as BaseSocialSignupForm
from django import forms
from django.contrib.auth import get_user_model, password_validation


class SocialSignupForm(BaseSocialSignupForm):
    """Shown after Google/Facebook sign-in. The user is NOT created until this
    form is complete. Adds the password fields that allauth leaves out.
    (first name, last name and birthday come from SignupExtraFields)"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password1"] = PasswordField(
            label="Create password",
            autocomplete="new-password",
            help_text=password_validation.password_validators_help_text_html(),
        )
        self.fields["password2"] = PasswordField(
            label="Confirm password", autocomplete="new-password"
        )
        # an email the provider already verified can't be swapped for another one
        if self.initial.get("email") and "email" in self.fields:
            self.fields["email"].widget.attrs["readonly"] = True

    def clean_email(self):
        provided = self.initial.get("email")
        if provided:
            self.cleaned_data["email"] = provided
        return super().clean_email()

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password1")
        if password:
            dummy = get_user_model()()
            user_username(dummy, cleaned.get("username"))
            user_email(dummy, cleaned.get("email"))
            try:
                get_account_adapter().clean_password(password, user=dummy)
            except forms.ValidationError as exc:
                self.add_error("password1", exc)
        if password and cleaned.get("password2") and password != cleaned["password2"]:
            self.add_error("password2", "You must type the same password each time.")
        return cleaned
