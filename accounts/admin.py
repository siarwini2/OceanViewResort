# accounts/admin.py
from django.contrib import admin
from django.contrib.admin.utils import unquote
from django.contrib.auth.admin import UserAdmin
from django.http import Http404
from .models import User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ("username", "get_full_name", "email", "role", "is_active")
    list_filter = ("role", "is_active")
    fieldsets = (
        (None, {"fields": ("username", "password")}),
        ("Personal info", {"fields": ("first_name", "middle_name", "last_name", "email", "phone", "birth_date", "points")}),
        ("Hotel info", {"fields": ("role",)}),
        ("Status", {"fields": ("is_active",)}),
    )
    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": ("username", "first_name", "last_name", "email", "phone",
                       "role", "password1", "password2"),
        }),
    )

    def formfield_for_choice_field(self, db_field, request, **kwargs):
        if db_field.name == "role":
            kwargs["choices"] = [(User.Role.STAFF, "Staff")]
        return super().formfield_for_choice_field(db_field, request, **kwargs)

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.role in (User.Role.ADMIN, User.Role.GUEST):
            return ("role",)
        return ()
    
    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if obj is not None and obj.role == User.Role.ADMIN:
            return ((None, {"fields": ("username",)}), *fieldsets[1:])
        return fieldsets

    def user_change_password(self, request, id, form_url=""):
        target = self.get_object(request, unquote(id))
        if target is not None and target.role == User.Role.ADMIN:
            raise Http404
        return super().user_change_password(request, id, form_url)

    def has_delete_permission(self, request, obj=None):
        if obj and obj.role == User.Role.ADMIN:
            return False
        return super().has_delete_permission(request, obj)

    # Safety net: anything created through "Add user" is staff
    def save_model(self, request, obj, form, change):
        if not change:
            obj.role = User.Role.STAFF
        super().save_model(request, obj, form, change)
