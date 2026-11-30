from django.apps import AppConfig


class TrackerConfig(AppConfig):
    name = "tracker"

    def ready(self):
        from . import steam_sync  # Registers the allauth signal receivers.
