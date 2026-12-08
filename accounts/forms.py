# accounts/forms.py
# NOTE: keep this file free of allauth imports. allauth imports this module while it is
# still loading its own forms, so importing allauth forms here would crash the server.
from datetime import date

from django import forms


class SignupExtraFields(forms.Form):


    first_name = forms.CharField(max_length=150, label="First name")
    last_name = forms.CharField(max_length=150, label="Last name")
    birth_date = forms.DateField(
        label="Birthday",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )

    def clean_birth_date(self):
        value = self.cleaned_data["birth_date"]
        if value > date.today():
            raise forms.ValidationError("Birthday cannot be in the future.")
        return value

    def signup(self, request, user):
        # allauth calls this right after it creates the user
        user.first_name = self.cleaned_data["first_name"]
        user.last_name = self.cleaned_data["last_name"]
        user.birth_date = self.cleaned_data["birth_date"]
        user.save()
