from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import User, UserProfile, UserDailyLogin


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    verbose_name_plural = "Profile"


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    inlines = [UserProfileInline]
    list_display  = ["username", "email", "is_admin_user", "voice_enrolled", "profile_completed", "created_at"]
    list_filter   = ["is_admin_user", "voice_enrolled", "profile_completed", "is_active"]
    search_fields = ["username", "email", "first_name", "last_name"]
    ordering      = ["-created_at"]

    fieldsets = BaseUserAdmin.fieldsets + (
        ("E-lib Voice", {
            "fields": ("voice_enrolled", "profile_completed", "is_admin_user")
        }),
    )


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display  = ["user", "age", "gender", "preferred_genres"]
    search_fields = ["user__username", "user__email"]


@admin.register(UserDailyLogin)
class UserDailyLoginAdmin(admin.ModelAdmin):
    list_display  = ["user", "login_date", "login_at"]
    list_filter   = ["login_date"]
    search_fields = ["user__username"]
    ordering      = ["-login_at"]
