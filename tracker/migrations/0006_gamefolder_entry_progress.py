from django.conf import settings
from django.db import migrations, models as m


class Migration(migrations.Migration):
    dependencies = [("tracker", "0005_entry_achievement_counts")]
    operations = [
        migrations.CreateModel(
            name="GameFolder",
            fields=[
                ("id", m.BigAutoField(primary_key=True, auto_created=True, serialize=False, verbose_name="ID")),
                ("name", m.CharField(max_length=80)),
                ("created_at", m.DateTimeField(auto_now_add=True)),
                ("user", m.ForeignKey(on_delete=m.CASCADE, related_name="game_folders", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["name", "pk"], "constraints": [m.UniqueConstraint(fields=["user", "name"], name="unique_user_folder_name")]},
        ),
        migrations.AddField("entry", "folder", m.ForeignKey(
            to="tracker.gamefolder", on_delete=m.SET_NULL, null=True, blank=True, related_name="entries",
        )),
        migrations.AddField("entry", "started_date_unknown", m.BooleanField(default=False)),
        migrations.AddConstraint("entry", m.CheckConstraint(condition=m.Q(started_date_unknown=False) | m.Q(started__isnull=True), name="unknown_start_without_date")),
    ]
