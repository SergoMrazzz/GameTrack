from django.conf import settings
from django.db import migrations, models
from django.utils import timezone


class Migration(migrations.Migration):
    dependencies = [("tracker", "0002_user_steam_api_key_encrypted")]
    operations = [
        migrations.AddField(
            model_name="user", name="steam_nickname",
            field=models.CharField(max_length=150, blank=True, default="", editable=False),
        ),
        migrations.AddField(
            model_name="user", name="steam_avatar_url",
            field=models.URLField(max_length=500, blank=True, default="", editable=False),
        ),
        migrations.CreateModel(
            name="SteamSync",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("steam_id", models.CharField(max_length=20)),
                ("phase", models.CharField(max_length=16, default="library")),
                ("pending", models.JSONField(default=list)),
                ("total", models.PositiveIntegerField(default=0)),
                ("skipped", models.PositiveIntegerField(default=0)),
                ("retries", models.PositiveSmallIntegerField(default=0)),
                ("due_at", models.DateTimeField(db_index=True, default=timezone.now)),
                ("lease", models.CharField(max_length=32, blank=True, default="")),
                ("lease_until", models.DateTimeField(null=True, blank=True)),
                ("message", models.CharField(max_length=240, blank=True, default="")),
                ("user", models.OneToOneField(
                    on_delete=models.CASCADE, related_name="steam_sync", to=settings.AUTH_USER_MODEL,
                )),
            ],
        ),
    ]
