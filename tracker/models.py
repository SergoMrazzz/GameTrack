from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models as m
from django.utils import timezone


class User(AbstractUser):
    steam_api_key_encrypted = m.TextField(blank=True, default="", editable=False)
    avatar = m.ImageField(upload_to="avatars/", blank=True)
    steam_nickname = m.CharField(max_length=150, blank=True, default="", editable=False)
    steam_avatar_url = m.URLField(max_length=500, blank=True, default="", editable=False)
    public = m.BooleanField(default=False)
    last_import = m.DateTimeField(null=True, blank=True)
    import_added = m.PositiveIntegerField(default=0)
    import_updated = m.PositiveIntegerField(default=0)

    @property
    def display_name(self):
        return self.first_name.strip() or self.steam_nickname or self.username

    @property
    def profile_avatar(self):
        return self.avatar.url if self.avatar else self.steam_avatar_url

    @property
    def steam_id(self):
        return self.socialaccount_set.filter(provider="steam").values_list("uid", flat=True).first()


class Status(m.TextChoices):
    WANT_TO_PLAY = "WANT_TO_PLAY", "Chcę zagrać"
    PLAYING = "PLAYING", "Gram"
    ON_HOLD = "ON_HOLD", "Wstrzymana"
    COMPLETED = "COMPLETED", "Ukończona"
    PERFECT = "PERFECT", "100%"
    DROPPED = "DROPPED", "Porzucona"


class Genre(m.Model):
    name = m.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name


class Platform(m.Model):
    name = m.CharField(max_length=50, unique=True)

    def __str__(self):
        return self.name


class Game(m.Model):
    title = m.CharField(max_length=255, db_index=True)
    description = m.TextField(blank=True)
    developer = m.CharField(max_length=255, blank=True)
    release_date = m.DateField(null=True, blank=True)
    steam_app_id = m.PositiveIntegerField(unique=True, null=True, blank=True)
    cover = m.ImageField(upload_to="covers/", blank=True)
    cover_url = m.URLField(max_length=255, blank=True)
    last_synced = m.DateTimeField(null=True, blank=True)
    genres = m.ManyToManyField(Genre, blank=True)
    platforms = m.ManyToManyField(Platform, blank=True)

    def __str__(self):
        return self.title

    @property
    def artwork(self):
        if self.cover:
            return self.cover.url
        return self.cover_url


class GameFolder(m.Model):
    user = m.ForeignKey(User, on_delete=m.CASCADE, related_name="game_folders")
    name = m.CharField(max_length=80)
    created_at = m.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name", "pk"]
        constraints = [m.UniqueConstraint(fields=["user", "name"], name="unique_user_folder_name")]

    def __str__(self):
        return self.name


class Entry(m.Model):
    user = m.ForeignKey(User, on_delete=m.CASCADE, related_name="library")
    game = m.ForeignKey(Game, on_delete=m.CASCADE)
    platform = m.ForeignKey(Platform, on_delete=m.SET_NULL, blank=True, null=True)
    status = m.CharField(max_length=20, default=Status.WANT_TO_PLAY, choices=Status.choices)
    rating = m.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(10)])
    minutes = m.PositiveIntegerField(default=0)
    last_played_at = m.DateTimeField(null=True, blank=True, db_index=True)
    minutes_2weeks = m.PositiveIntegerField(null=True, blank=True)
    recent_rank = m.PositiveIntegerField(null=True, blank=True)
    steam_achievement_percent = m.PositiveSmallIntegerField(null=True, blank=True)
    steam_achievements_total = m.PositiveIntegerField(null=True, blank=True)
    steam_achievements_unlocked = m.PositiveIntegerField(null=True, blank=True)
    folder = m.ForeignKey(GameFolder, on_delete=m.SET_NULL, null=True, blank=True, related_name="entries")
    started = m.DateField(blank=True, null=True)
    started_date_unknown = m.BooleanField(default=False)
    finished = m.DateField(blank=True, null=True)
    favorite = m.BooleanField(default=False)
    notes = m.TextField(blank=True)
    added = m.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-added", "-pk"]
        constraints = [
            m.UniqueConstraint(fields=["user", "game"], name="unique_library_game"),
            m.CheckConstraint(condition=m.Q(rating__isnull=True) | m.Q(rating__range=(1, 10)), name="valid_rating"),
            m.CheckConstraint(condition=m.Q(status__in=Status.values), name="valid_status"),
            m.CheckConstraint(condition=m.Q(started_date_unknown=False) | m.Q(started__isnull=True), name="unknown_start_without_date"),
        ]

    def clean(self):
        super().clean()
        if self.folder_id and not GameFolder.objects.filter(pk=self.folder_id, user_id=self.user_id).exists():
            raise ValidationError({"folder": "Wybierz folder należący do właściciela gry."})

    @property
    def achievement_progress(self):
        if self.steam_achievements_total == 0:
            return None
        if self.steam_achievement_percent is not None:
            return self.steam_achievement_percent
        achievements = [goal for goal in self.goals.all() if goal.steam_key]
        if not achievements:
            return None
        return round(100 * sum(goal.done for goal in achievements) / len(achievements))

    @property
    def progress(self):
        goals = list(self.goals.all())
        return round(sum(goal.done for goal in goals) * 100 / len(goals)) if goals else 0


class Goal(m.Model):
    entry = m.ForeignKey(Entry, on_delete=m.CASCADE, related_name="goals")
    title = m.CharField(max_length=200)
    description = m.TextField(blank=True)
    done = m.BooleanField(default=False)
    done_at = m.DateTimeField(null=True, blank=True)
    steam_key = m.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ["pk"]
        constraints = [m.UniqueConstraint(
            fields=["entry", "steam_key"], condition=~m.Q(steam_key=""), name="unique_steam_achievement",
        )]

    def set_done(self, done):
        self.done = done
        self.done_at = (self.done_at or timezone.now()) if done else None
        self.save(update_fields=["done", "done_at"])

class SteamSync(m.Model):
    user = m.OneToOneField(User, on_delete=m.CASCADE, related_name="steam_sync")
    steam_id = m.CharField(max_length=20)
    phase = m.CharField(max_length=16, default="library")
    pending = m.JSONField(default=list)
    total = m.PositiveIntegerField(default=0)
    skipped = m.PositiveIntegerField(default=0)
    retries = m.PositiveSmallIntegerField(default=0)
    due_at = m.DateTimeField(default=timezone.now, db_index=True)
    lease = m.CharField(max_length=32, blank=True, default="")
    lease_until = m.DateTimeField(null=True, blank=True)
    message = m.CharField(max_length=240, blank=True, default="")

    @property
    def active(self):
        return self.phase in {"library", "recent", "achievements"}
