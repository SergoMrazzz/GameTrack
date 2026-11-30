from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Entry, Game, Genre, Goal, Platform, User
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


admin.site.register([Entry, Genre, Goal, Platform])
