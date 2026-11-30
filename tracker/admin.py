from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Entry, Game, GameFolder, Genre, Goal, Platform, User
from .steam import SteamError, sync_game


@admin.register(User)
class TrackerUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("GameTrack", {"fields": ("avatar", "public")}),)


@admin.register(Game)
class GameAdmin(admin.ModelAdmin):
    search_fields = ["title"]
    actions = ["sync_selected"]

    @admin.action(description="Synchronizuj wybrane gry ze Steam", permissions=["change"])
    def sync_selected(self, request, queryset):
        for game in queryset.filter(steam_app_id__isnull=False):
            try:
                sync_game(game, force=True)
            except SteamError as error:
                self.message_user(request, f"{game.title} — {error}", level="warning")


@admin.register(GameFolder)
class GameFolderAdmin(admin.ModelAdmin):
    list_display = ["name", "user", "created_at"]
    search_fields = ["name", "user__username"]

    def get_readonly_fields(self, request, obj=None):
        return ("user",) if obj else ()


admin.site.register([Entry, Genre, Goal, Platform])
