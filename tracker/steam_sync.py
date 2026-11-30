from datetime import timedelta
from math import ceil
from uuid import uuid4

from allauth.account.signals import user_logged_in
from allauth.socialaccount.signals import social_account_added, social_account_removed
from django.db import transaction
from django.db.models import Q
from django.dispatch import receiver
from django.utils import timezone

from . import steam
from .models import Entry, SteamSync, User

ACTIVE = ("library", "recent", "achievements")
START = "Pobieranie biblioteki ze Steam…"


def enqueue(user, *, manual=False):
    if not steam.has_api_key(user):
        return False
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=user.pk)
        steam_id = user.steam_id
        if not user.is_active or not steam_id or not steam.has_api_key(user):
            return False
        job, created = SteamSync.objects.select_for_update().get_or_create(
            user=user, defaults={"steam_id": steam_id, "message": START},
        )
        if created or (job.steam_id == steam_id and job.active):
            return True
        if job.steam_id == steam_id and job.phase in ("failed", "paused") and job.retries and job.due_at > timezone.now():
            SteamSync.objects.filter(pk=job.pk).update(
                phase="achievements" if job.pending else "library", retries=0,
                message="Oczekiwanie na ponowną próbę Steam…",
            )
            return True
        if (not manual and job.steam_id == steam_id
                and job.due_at > timezone.now() - timedelta(minutes=15)):
            return False
        SteamSync.objects.filter(pk=job.pk).update(
            steam_id=steam_id, phase="library", pending=[], total=0, skipped=0,
            retries=0, due_at=timezone.now(), lease="", lease_until=None, message=START,
        )
    return True


def status(job):
    if job is None:
        return {"active": False, "message": "Brak zadania synchronizacji.", "wait": 0}
    ready_at = max(job.due_at, job.lease_until) if job.lease_until else job.due_at
    wait = max(1, ceil((ready_at - timezone.now()).total_seconds()))
    return {"active": job.active, "phase": job.phase, "message": job.message, "wait": wait}


def run_step(user):
    job = SteamSync.objects.filter(user=user).first()
    if not job or not job.active:
        return status(job)
    now = timezone.now()
    token = uuid4().hex
    claimed = SteamSync.objects.filter(pk=job.pk, phase__in=ACTIVE, due_at__lte=now).filter(
        Q(lease_until__isnull=True) | Q(lease_until__lte=now)
    ).update(lease=token, lease_until=now + timedelta(seconds=90))
    if not claimed:
        job.refresh_from_db()
        return status(job)
    job.refresh_from_db()
    if job.lease != token:
        return status(job)
    user = job.user
    change = {"lease": "", "lease_until": None, "due_at": now + timedelta(seconds=1), "retries": 0}
    try:
        if not user.is_active or user.steam_id != job.steam_id:
            raise steam.SteamError("Powiązanie Steam zmieniło się. Uruchom nową synchronizację.")
        if not steam.has_api_key(user):
            raise steam.SteamError("Dodaj klucz Steam Web API, aby wznowić import.")
        change.update(process(user, job))
    except steam.SteamRetry as error:
        attempts = job.retries + 1
        delay = max(error.delay, min(3600, 5 * 2 ** min(attempts, 8)))
        change.update(retries=attempts, due_at=timezone.now() + timedelta(seconds=delay))
        if attempts >= 5:
            if job.phase == "recent":
                change.update(after_recent(job.pending, "Lista ostatnich gier jest chwilowo niedostępna."), retries=0)
            elif job.phase == "achievements":
                change.update(
                    phase="paused",
                    message="Biblioteka jest aktualna. Reszta osiągnięć poczeka na kolejną synchronizację.",
                )
            else:
                change.update(phase="failed", message="Steam nadal jest niedostępny. Spróbuj ponownie później.")
        else:
            change["message"] = str(error)
    except steam.SteamError as error:
        change.update(phase="failed", message=str(error)[:240])
    change["due_at"] = max(change["due_at"], timezone.now() + timedelta(seconds=1))
    SteamSync.objects.filter(pk=job.pk, lease=token).update(**change)
    job.refresh_from_db()
    return status(job)


def after_recent(app_ids, note=""):
    if not app_ids:
        return {"phase": "done", "message": note or "Synchronizacja zakończona. Brak gier."}
    return {"phase": "achievements", "pending": app_ids, "total": len(app_ids),
            "message": f"{note} Osiągnięcia · 0/{len(app_ids)} gier".strip()}


def process(user, job):
    if job.phase == "library":
        _, _, pending = steam.import_library(user, include_apps=True)
        return {"phase": "recent", "pending": pending, "message": "Pobieranie ostatnio uruchamianych gier…"}
    if job.phase == "recent":
        try:
            recent = steam.import_recent(user)
        except steam.SteamRetry:
            raise
        except steam.SteamError:
            return after_recent(job.pending, "Steam nie udostępnił listy ostatnich gier.")
        return after_recent(list(dict.fromkeys([*recent, *job.pending])))

    app_id, *remaining = job.pending
    entry = Entry.objects.select_related("user", "game").filter(user=user, game__steam_app_id=app_id).first()
    skipped = job.skipped
    if entry:
        try:
            steam.import_achievements(entry)
        except steam.SteamRetry:
            raise
        except steam.SteamHTTPError as error:
            if error.status in (401, 403):
                raise
            skipped += 1
        except (steam.SteamError, Entry.DoesNotExist):
            skipped += 1
    else:
        skipped += 1
    if remaining:
        return {"pending": remaining, "skipped": skipped,
                "message": f"Osiągnięcia · {job.total - len(remaining)}/{job.total} gier"}
    return {"pending": [], "skipped": skipped, "phase": "done",
            "message": f"Synchronizacja zakończona. Gry: {job.total}. Pominięte osiągnięcia: {skipped}."}


def after_steam(user, sociallogin):
    account = sociallogin.account
    if account.provider == "steam" and user.steam_id == account.uid:
        steam.save_profile(user, account.extra_data or {})
        enqueue(user)


@receiver(user_logged_in, dispatch_uid="gametrack.steam.login")
def steam_login(sender, user, sociallogin=None, **kwargs):
    if sociallogin is not None:
        after_steam(user, sociallogin)


@receiver(social_account_added, dispatch_uid="gametrack.steam.connect")
def steam_connect(sender, sociallogin, **kwargs):
    after_steam(sociallogin.user, sociallogin)


@receiver(social_account_removed, dispatch_uid="gametrack.steam.disconnect")
def steam_disconnect(sender, request, socialaccount, **kwargs):
    if socialaccount.provider != "steam":
        return
    user = request.user
    account = user.socialaccount_set.filter(provider="steam").order_by("pk").first()
    steam.save_profile(user, account.extra_data if account else {}, clear=True)
    if account:
        enqueue(user)
