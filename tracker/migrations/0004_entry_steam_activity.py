from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("tracker", "0003_steam_profile_and_sync")]
    operations = [
        migrations.AddField("entry", "last_played_at", models.DateTimeField(null=True, blank=True, db_index=True)),
        migrations.AddField("entry", "minutes_2weeks", models.PositiveIntegerField(null=True, blank=True)),
        migrations.AddField("entry", "recent_rank", models.PositiveIntegerField(null=True, blank=True)),
        migrations.AddField("entry", "steam_achievement_percent", models.PositiveSmallIntegerField(null=True, blank=True)),
    ]
