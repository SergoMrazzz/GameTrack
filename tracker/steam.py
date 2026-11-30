from base64 import urlsafe_b64encode
from datetime import datetime, timedelta, timezone as utc
from email.utils import parsedate_to_datetime
from hmac import digest
import re
from urllib.parse import urlsplit
from xml.etree import ElementTree

import requests
from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.html import strip_tags
from django.views.decorators.debug import sensitive_variables

from .models import Entry, Game, Genre, Goal, Platform, Status, User


class SteamError(Exception):
    pass


class SteamRetry(SteamError):
    def __init__(self, delay):
        super().__init__("Steam jest chwilowo niedostępny. Synchronizacja zostanie wznowiona.")
        self.delay = delay


class SteamRateLimit(SteamRetry):
    def __init__(self, delay):
        super().__init__(delay)
        self.args = ("Steam ogranicza liczbę zapytań. Spróbujemy ponownie po przerwie.",)


class SteamHTTPError(SteamError):
    def __init__(self, status):
        if status in (401, 403):
            message = "Steam odmówił dostępu. Sprawdź klucz API i prywatność konta."
        else:
            message = f"Steam nie obsłużył zapytania (HTTP {status})."
        super().__init__(message)
        self.status = status


class AchievementsUnavailable(SteamError):
    pass


def retry_after(value):
    if value and value.isascii() and value.isdecimal():
        return max(15, min(86400, int(value[:10])))
    if value:
        try:
            seconds = (parsedate_to_datetime(value) - timezone.now()).total_seconds()
            return max(15, min(86400, int(seconds) + 1))
        except (TypeError, ValueError, OverflowError):
            pass
    return 30


def _cipher(secret):
    material = digest(secret.encode("utf-8"), b"GameTrack/steam-web-api/v1", "sha256")
    return Fernet(urlsafe_b64encode(material))


@sensitive_variables("api_key")
def encrypt_api_key(api_key):
    return _cipher(settings.SECRET_KEY).encrypt(api_key.encode("ascii")).decode("ascii")


def has_saved_api_key(user):
    return bool(user and user.is_authenticated and user.steam_api_key_encrypted)


def has_api_key(user=None):
    return has_saved_api_key(user) or bool(settings.STEAM_API_KEY)


@sensitive_variables("rings")
def effective_api_key(user=None):
    if not has_saved_api_key(user):
        return settings.STEAM_API_KEY
    rings = MultiFernet([_cipher(secret) for secret in (
        settings.SECRET_KEY, *settings.SECRET_KEY_FALLBACKS,
    )])
    try:
        return rings.decrypt(user.steam_api_key_encrypted.encode("ascii")).decode("ascii")
    except (InvalidToken, UnicodeError):
        raise SteamError("Zapisz klucz Steam ponownie w ustawieniach konta.") from None


@sensitive_variables("params", "result")
def request_json(url, **params):
    try:
        result = requests.get(url, params=params, timeout=(3.05, 5), allow_redirects=False)
        if result.status_code == 429:
            raise SteamRateLimit(retry_after(result.headers.get("Retry-After")))
        if result.status_code >= 500:
            raise SteamRetry(30)
        if not 200 <= result.status_code < 300:
            if result.status_code in (403, 422) and "/GetPlayerAchievements/" in url:
                reason = result.text[:8192].casefold()
                if any(phrase in reason for phrase in ("requested app has no stats", "game has no achievements", "game does not have stats")):
                    raise AchievementsUnavailable("Ta gra nie udostępnia osiągnięć.")
            raise SteamHTTPError(result.status_code)
        data = result.json()
        if not isinstance(data, dict):
            raise ValueError("Unexpected Steam response")
        return data
    except (requests.Timeout, requests.ConnectionError):
        raise SteamRetry(30) from None
    except (requests.RequestException, ValueError):
        raise SteamError("Nie udało się odczytać odpowiedzi Steam.") from None


@sensitive_variables("api_key")
def web(path, *, user=None, **params):
    api_key = effective_api_key(user)
    if not api_key:
        raise SteamError("Dodaj klucz Steam Web API w ustawieniach konta.")
    return request_json(f"https://api.steampowered.com/{path}/", key=api_key, **params)


def header(app_id):
    return f"https://cdn.akamai.steamstatic.com/steam/apps/{app_id}/header.jpg"


AVATAR_HOSTS = {
    "avatars.steamstatic.com", "avatars.akamai.steamstatic.com",
    "avatars.cloudflare.steamstatic.com", "avatars.fastly.steamstatic.com",
    "steamcdn-a.akamaihd.net", "cdn.cloudflare.steamstatic.com",
    "cdn.akamai.steamstatic.com", "media.steampowered.com",
}


def valid_avatar(value):
    if not isinstance(value, str) or len(value) > 500:
        return ""
    try:
        url = urlsplit(value)
    except ValueError:
        return ""
    if url.scheme == "https" and url.netloc.lower() in AVATAR_HOSTS and url.path.startswith("/"):
        return value
    return ""


def public_player(steam_id):
    """Best-effort public Steam Community profile, without an API key."""
    if not re.fullmatch(r"[0-9]{17}", steam_id):
        return {}
    try:
        with requests.get(
            f"https://steamcommunity.com/profiles/{steam_id}/",
            params={"xml": 1}, timeout=(2, 3), stream=True, allow_redirects=False,
        ) as response:
            if response.status_code != 200:
                return {}
            body = bytearray()
            for chunk in response.iter_content(8192):
                body.extend(chunk)
                if len(body) > 256_000:
                    return {}
        if b"<!DOCTYPE" in body or b"<!ENTITY" in body or b"\0" in body:
            return {}
        root = ElementTree.fromstring(body)
        if root.findtext("steamID64") != steam_id:
            return {}
        return {"personaname": root.findtext("steamID") or "", "avatarfull": root.findtext("avatarFull") or ""}
    except (requests.RequestException, ElementTree.ParseError, ValueError):
        return {}


def player_profile(steam_id, user=None):
    profile = {}
    if has_api_key(user):
        try:
            data = web("ISteamUser/GetPlayerSummaries/v0002", user=user, steamids=steam_id)
            profile = next((row for row in (data.get("response") or {}).get("players", [])
                            if row.get("steamid") == steam_id), {})
        except SteamError:
            pass
    if not profile:
        profile = public_player(steam_id)
    return {
        "steamid": steam_id,
        "personaname": str(profile.get("personaname") or "").strip()[:150],
        "avatarfull": valid_avatar(profile.get("avatarfull")),
    }


def save_profile(user, data, *, clear=False):
    nickname = str(data.get("personaname") or "").strip()[:150]
    avatar = valid_avatar(data.get("avatarfull"))
    fields = {}
    if nickname or clear:
        fields["steam_nickname"] = nickname
    if avatar or clear:
        fields["steam_avatar_url"] = avatar
    if fields:
        User.objects.filter(pk=user.pk).update(**fields)
        for name, value in fields.items():
            setattr(user, name, value)


def game_records(rows):
    if not isinstance(rows, list):
        raise SteamError("Steam zwrócił nieprawidłową listę gier.")
    return {row["appid"]: row for row in rows if isinstance(row, dict)
            and type(row.get("appid")) is int and 0 < row["appid"] <= 2_147_483_647}


def steam_minutes(value):
    return min(value, 2_147_483_647) if type(value) is int and value >= 0 else None


def launch_time(value):
    if type(value) is not int or value <= 0:
        return None
    try:
        parsed = datetime.fromtimestamp(value, tz=utc.utc)
    except (OverflowError, OSError, ValueError):
        return None
    return parsed if parsed <= timezone.now() + timedelta(minutes=5) else None


def update_entry(user, pc, item, *, rank=None):
    app_id = item["appid"]
    name = item.get("name")
    game, _ = Game.objects.get_or_create(steam_app_id=app_id, defaults={
        "title": (name.strip() if isinstance(name, str) and name.strip() else f"Steam #{app_id}")[:255],
        "cover_url": header(app_id),
    })
    if not game.cover_url and not game.cover:
        Game.objects.filter(pk=game.pk, cover_url="", cover="").update(cover_url=header(app_id))
    total = steam_minutes(item.get("playtime_forever"))
    entry, created = Entry.objects.get_or_create(user=user, game=game, defaults={
        "minutes": total or 0, "platform": pc,
        "status": Status.PLAYING if total else Status.WANT_TO_PLAY,
    })
    updates = {}
    if total is not None:
        updates["minutes"] = total
    played_at = launch_time(item.get("rtime_last_played"))
    if played_at and (entry.last_played_at is None or played_at > entry.last_played_at):
        updates["last_played_at"] = played_at
    if rank is not None:
        updates["recent_rank"] = rank
        updates["minutes_2weeks"] = steam_minutes(item.get("playtime_2weeks"))
    if updates:
        Entry.objects.filter(pk=entry.pk).update(**updates)
    return created


def import_recent(user):
    steam_id = user.steam_id
    if not steam_id:
        raise SteamError("Najpierw połącz konto Steam.")
    response = web("IPlayerService/GetRecentlyPlayedGames/v0001", user=user, steamid=steam_id)
    data = response.get("response") or {}
    if not isinstance(data, dict) or ("games" not in data and data.get("total_count") != 0):
        raise SteamError("Steam nie udostępnił listy ostatnio uruchamianych gier.")
    records = game_records(data.get("games", []))
    with transaction.atomic():
        current = User.objects.select_for_update().get(pk=user.pk)
        if current.steam_id != steam_id:
            raise SteamError("Powiązanie Steam zmieniło się.")
        pc, _ = Platform.objects.get_or_create(name="PC")
        Entry.objects.filter(user=current, game__steam_app_id__isnull=False).update(
            recent_rank=None, minutes_2weeks=None,
        )
        for rank, item in enumerate(records.values(), 1):
            update_entry(current, pc, item, rank=rank)
    return list(records)


def import_library(user, *, include_apps=False):
    steam_id = user.steam_id
    if not steam_id:
        raise SteamError("Najpierw połącz konto Steam.")
    players = web("ISteamUser/GetPlayerSummaries/v0002", user=user, steamids=steam_id).get("response", {}).get("players", [])
    if not players or players[0].get("communityvisibilitystate") != 3:
        raise SteamError("Ustaw profil Steam i szczegóły gier jako publiczne.")
    data = web("IPlayerService/GetOwnedGames/v0001", user=user, steamid=steam_id, include_appinfo=1,
               include_played_free_games=1).get("response") or {}
    if not isinstance(data, dict) or ("games" not in data and data.get("game_count") != 0):
        raise SteamError("Ustaw szczegóły gier Steam jako publiczne.")
    games = data.get("games", [])
    if not isinstance(games, list):
        raise SteamError("Steam zwrócił nieprawidłową bibliotekę.")
    records = {item["appid"]: item for item in games if isinstance(item, dict)
               and type(item.get("appid")) is int and 0 < item["appid"] <= 2_147_483_647}
    with transaction.atomic():
        pc, _ = Platform.objects.get_or_create(name="PC")
        user = User.objects.select_for_update().get(pk=user.pk)
        if user.steam_id != steam_id:
            raise SteamError("Powiązanie Steam zmieniło się. Uruchom import ponownie.")
        save_profile(user, players[0])
        added = 0
        for item in records.values():
            added += int(update_entry(user, pc, item))
        user.last_import = timezone.now()
        user.import_added = added
        user.import_updated = len(records) - added
        user.save(update_fields=["last_import", "import_added", "import_updated"])
    result = (added, len(records) - added)
    return (*result, sorted(records)) if include_apps else result


def sync_game(game, force=False):
    if game.steam_app_id is None:
        raise SteamError("Gra jest spoza Steam.")
    if not force and game.last_synced and game.last_synced > timezone.now() - timedelta(days=14):
        return False
    response = request_json("https://store.steampowered.com/api/appdetails", appids=game.steam_app_id, l="english")
    data = (response.get(str(game.steam_app_id)) or {}).get("data")
    if not data:
        raise SteamError("Steam Store nie udostępnia danych tej gry.")
    release = (data.get("release_date") or {}).get("date", "")
    with transaction.atomic():
        game.title = (data.get("name") or game.title)[:255]
        game.description = strip_tags(data.get("short_description", ""))
        game.developer = ", ".join(data.get("developers", []))[:255]
        game.cover_url = (data.get("header_image") or header(game.steam_app_id))[:255]
        game.last_synced = timezone.now()
        for pattern in ("%d %b, %Y", "%b %d, %Y", "%Y-%m-%d"):
            try:
                game.release_date = datetime.strptime(release, pattern).date()
                break
            except ValueError:
                continue
        game.save(update_fields=["title", "description", "developer", "cover_url", "release_date", "last_synced"])
        game.genres.set(Genre.objects.get_or_create(name=row["description"][:100])[0] for row in data.get("genres", []))
        for flag, name in (("windows", "PC"), ("mac", "macOS"), ("linux", "Linux")):
            if data.get("platforms", {}).get(flag):
                game.platforms.add(Platform.objects.get_or_create(name=name)[0])
    return True


def import_achievements(entry):
    steam_id = entry.user.steam_id
    if not steam_id or not entry.game.steam_app_id:
        raise SteamError("Połącz konto Steam i wybierz grę ze Steam.")
    try:
        result = web("ISteamUserStats/GetPlayerAchievements/v0001", user=entry.user, steamid=steam_id,
                     appid=entry.game.steam_app_id, l="polish").get("playerstats") or {}
    except SteamHTTPError as error:
        if error.status not in (400, 404):
            raise
        raise AchievementsUnavailable("Ta gra nie udostępnia osiągnięć.") from None
    if not isinstance(result, dict):
        raise SteamError("Steam zwrócił nieprawidłowe statystyki gry.")
    if not result.get("success"):
        reason = str(result.get("error") or "").casefold()
        if any(text in reason for text in ("profile is not public", "private profile", "invalid api key",
                                            "access is denied", "access denied")):
            raise SteamHTTPError(403)
        raise AchievementsUnavailable("Ta gra nie udostępnia listy osiągnięć.")
    added = 0
    with transaction.atomic():
        current = User.objects.select_for_update().get(pk=entry.user_id)
        if current.steam_id != steam_id:
            raise SteamError("Powiązanie Steam zmieniło się.")
        entry = Entry.objects.select_for_update().get(pk=entry.pk)
        rows = result.get("achievements") or []
        if not isinstance(rows, list):
            raise SteamError("Steam zwrócił nieprawidłową listę osiągnięć.")
        achievements = {row["apiname"]: row for row in rows if isinstance(row, dict)
                        and isinstance(row.get("apiname"), str) and 0 < len(row["apiname"]) <= 100}
        for key, row in achievements.items():
            goal, created = Goal.objects.get_or_create(entry=entry, steam_key=key, defaults={
                "title": (row.get("name") or key)[:200], "description": row.get("description", ""),
            })
            goal.set_done(row.get("achieved") == 1)
            added += created
        total = len(achievements)
        unlocked = sum(row.get("achieved") == 1 for row in achievements.values())
        Entry.objects.filter(pk=entry.pk).update(
            steam_achievements_total=total,
            steam_achievements_unlocked=unlocked,
            steam_achievement_percent=round(100 * unlocked / total) if total else None,
        )
    return added
