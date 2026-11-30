from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("tracker", "0004_entry_steam_activity")]
    operations = [
        migrations.AddField("entry", "steam_achievements_total", models.PositiveIntegerField(null=True, blank=True)),
        migrations.AddField("entry", "steam_achievements_unlocked", models.PositiveIntegerField(null=True, blank=True)),
    ]
