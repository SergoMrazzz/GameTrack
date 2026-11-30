from collections import Counter
from datetime import date, timedelta
from html import unescape
from urllib.parse import urlsplit
from uuid import uuid4

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Avg, Case, Count, F, Q, Sum, Value, When
from django.db.models.functions import Coalesce, ExtractMonth
from django.http import Http404, HttpResponseBadRequest, JsonResponse, QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST, require_http_methods

from . import steam, steam_sync
from .forms import BulkMove, FolderName, GoalForm, ManualGame, Profile, Progress, SteamKey
from .models import Entry, Game, GameFolder, Genre, Goal, Platform, Status, SteamSync, User

RECENT_ORDER = (F("recent_rank").asc(nulls_last=True), F("last_played_at").desc(nulls_last=True), "-pk")

SORTS = {
    "recent": ("Ostatnio uruchamiane", RECENT_ORDER),
    "new": ("Ostatnio dodane", ("-added", "-pk")),
    "name": ("Tytuł A–Z", ("game__title", "pk")),
    "rating": ("Ocena ↓", (F("rating").desc(nulls_last=True), "pk")),
    "time": ("Czas gry ↓", ("-minutes", "pk")),
}


def flags(request):
    job = SteamSync.objects.filter(user=request.user).first() if request.user.is_authenticated else None
    return {"demo": settings.DEMO, "steam_enabled": steam.has_api_key(request.user), "sync_job": job}


def screen(request, page, heading, **context):
    if page == "entry":
        game = context["row"].game
        context["game_description"] = (
            unescape(game.description) if game.steam_app_id is not None else game.description
        )
    return render(request, "screen.html", {"page": page, "heading": heading, **context})


def owned(request, pk):
    return get_object_or_404(Entry.objects.select_related("game", "platform"), user=request.user, pk=pk)


def entries_for(user):
    return Entry.objects.filter(user=user).select_related("game", "platform").prefetch_related("goals")


def library_return(request):
    candidate = request.POST.get("next", request.GET.get("next", ""))
    # Only accept the exact local library path, optionally followed by its query.
    if candidate.partition("?")[0] != reverse("library"):
        return ""
    if any(char in candidate for char in ("#", "\\", "\r", "\n", "\t")):
        return ""
    return candidate


def entry_url(pk, next_url):
    return reverse("entry", kwargs={"pk": pk}, query={"next": next_url} if next_url else None)


def library_showcase(rows, library_url):
    limit = 3
    candidates = rows.prefetch_related(None)
    has_artwork = Q(game__cover__gt="") | Q(game__cover_url__gt="")
    entries = list(candidates.filter(has_artwork).order_by("?")[:limit])
    if len(entries) < limit:
        selected_ids = [item.pk for item in entries]
        entries.extend(candidates.exclude(pk__in=selected_ids).order_by("?")[:limit - len(entries)])
    return [
        {
            "title": item.game.title,
            "cover_url": item.game.artwork,
            "url": entry_url(item.pk, library_url),
        }
        for item in entries
    ]


@login_required
def library(request):
    base = entries_for(request.user)
    filters = request.GET
    folders = list(request.user.game_folders.annotate(
        game_count=Count("entries", filter=Q(entries__user=request.user)),
    ))
    current_folder = next((item for item in folders if str(item.pk) == filters.get("folder")), None)
    if current_folder:
        base = base.filter(folder=current_folder)
    selected = filters.get("status", "")
    rows = base.filter(status=selected) if selected in Status.values else base
    if filters.get("q"):
        rows = rows.filter(game__title__icontains=filters["q"][:100])
    for key, field in (("platform", "platform_id"), ("genre", "game__genres__pk")):
        selected_id = filters.get(key, "")
        if selected_id.isascii() and selected_id.isdecimal() and len(selected_id) <= 18:
            rows = rows.filter(**{field: int(selected_id)})
    if filters.get("favorite") == "1":
        rows = rows.filter(favorite=True)
    only_recent = filters.get("recent") == "1"
    if only_recent:
        rows = rows.filter(
            Q(recent_rank__isnull=False) | Q(last_played_at__gte=timezone.now() - timedelta(days=14))
        )
    raw_year = filters.get("year", "")
    year = int(raw_year) if len(raw_year) <= 4 and raw_year.isascii() and raw_year.isdecimal() else 0
    if year:
        rows = rows.filter(game__release_date__year=year)

    if filters.get("draw") == "1":
        original = filters.copy()
        original.pop("draw", None)
        return_url = reverse("library", query=original)
        pk = rows.order_by("?").values_list("pk", flat=True).first()
        return redirect(entry_url(pk, return_url) if pk is not None else return_url)

    default_sort = "recent" if only_recent else "new"
    sort = filters.get("sort", default_sort)
    if sort not in SORTS:
        sort = default_sort
    rows = rows.order_by(*SORTS[sort][1])
    library_summary = rows.aggregate(total=Count("pk"), minutes=Sum("minutes", default=0), average=Avg("rating"))
    counts = Counter(base.order_by().values_list("status", flat=True))
    library_url = request.get_full_path()
    scope = {}
    if selected in Status.values:
        scope["status"] = selected
    if current_folder:
        scope["folder"] = current_folder.pk
    return screen(request, "library", "Moja biblioteka", total=sum(counts.values()), selected=selected,
                  tabs=[(code, label, counts[code]) for code, label in Status.choices], sorts=SORTS.items(),
                  platforms=Platform.objects.order_by("name"), genres=Genre.objects.order_by("name"),
                  pager=Paginator(rows, 24).get_page(filters.get("page")),
                  sort=sort, steam_id=request.user.steam_id, folders=folders,
                  current_folder=current_folder, bulk=BulkMove(folders=folders),
                  library_url=library_url, library_summary=library_summary,
                  library_clear_url=reverse("library", query=scope), release_year=year or "",
                  banner_showcase_games=library_showcase(rows, library_url))


@login_required
@require_POST
def manage_folder(request, pk=None):
    target = library_return(request) or reverse("library")
    action = request.POST.get("action")
    if (pk is None and action != "create") or (pk is not None and action not in {"rename", "delete"}):
        return HttpResponseBadRequest("Nieznana operacja.")
    try:
        with transaction.atomic():
            folders = request.user.game_folders.select_for_update()
            folder = get_object_or_404(folders, pk=pk) if pk is not None else None
            if action == "delete":
                folder.delete()
                path = urlsplit(target)
                query = QueryDict(path.query, mutable=True)
                if query.get("folder") == str(pk):
                    query.pop("folder")
                    target = reverse("library", query=query)
                messages.success(request, "Usunięto folder. Gry pozostały w bibliotece.")
            else:
                form = FolderName(request.POST)
                if not form.is_valid():
                    messages.error(request, form.errors["name"][0])
                elif folder:
                    folder.name = form.cleaned_data["name"]
                    folder.save(update_fields=["name"])
                    messages.success(request, "Zmieniono nazwę folderu.")
                else:
                    request.user.game_folders.create(name=form.cleaned_data["name"])
                    messages.success(request, "Utworzono folder.")
    except IntegrityError:
        messages.error(request, "Folder o tej nazwie już istnieje.")
    return redirect(target)


@login_required
@require_POST
def bulk_move(request):
    target = library_return(request) or reverse("library")
    raw_ids = request.POST.getlist("entries")
    if not 1 <= len(raw_ids) <= 24 or any(
        not value.isascii() or not value.isdecimal() or len(value) > 19 or not 0 < int(value) < 2**63
        for value in raw_ids
    ):
        return HttpResponseBadRequest("Nieprawidłowy wybór gier.")
    ids = {int(value) for value in raw_ids}

    with transaction.atomic():
        folders = request.user.game_folders.all()
        form = BulkMove(request.POST, folders=folders)
        if not form.is_valid():
            messages.error(request, "Wybierz dostępny status lub własny folder.")
            return redirect(target)
        status, folder = form.cleaned_data["status"], form.cleaned_data["folder"]
        updates = {}
        if folder:
            updates["folder"] = None if folder == "none" else get_object_or_404(
                folders.select_for_update(), pk=folder,
            )
        if status:
            updates["status"] = status
            today = timezone.localdate()
            if status == Status.PLAYING:
                updates["started"] = Case(
                    When(Q(started_date_unknown=True) | Q(finished__lt=today), then=F("started")),
                    default=Coalesce("started", Value(today)),
                )
            if status in {Status.COMPLETED, Status.PERFECT}:
                updates["finished"] = Case(
                    When(started__gt=today, then=F("finished")),
                    default=Coalesce("finished", Value(today)),
                )
        if not updates:
            messages.error(request, "Wybierz status lub folder.")
            return redirect(target)

        rows = request.user.library.filter(pk__in=ids)
        locked = list(rows.order_by("pk").select_for_update().values_list("pk", flat=True))
        if len(locked) != len(ids):
            return HttpResponseBadRequest("Nieprawidłowy wybór gier.")
        updated = rows.update(**updates)
    messages.success(request, f"Zaktualizowano gry: {updated}.")
    return redirect(target)


@login_required
def catalog(request):
    query = request.GET.get("q", "").strip()[:100]
    page = Paginator(Game.objects.filter(title__icontains=query).order_by("title", "pk"), 24).get_page(request.GET.get("page"))
    owned_ids = set(request.user.library.values_list("game_id", flat=True))
    return screen(request, "catalog", "Katalog gier", pager=page, owned_ids=owned_ids, q=query)


@login_required
@require_POST
def catalog_add(request, pk):
    game = get_object_or_404(Game, pk=pk)
    entry, _ = Entry.objects.get_or_create(user=request.user, game=game,
                                           defaults={"platform": game.platforms.first()})
    return redirect("entry", pk=entry.pk)


@login_required
def manual(request):
    form = ManualGame(request.POST if request.method == "POST" else None, request.FILES)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            game = form.save()
            platform = form.cleaned_data["platform"]
            if platform:
                game.platforms.add(platform)
            row = Entry.objects.create(user=request.user, game=game, platform=platform)
        return redirect("entry", pk=row.pk)
    return screen(request, "form", "Dodaj grę ręcznie", form=form)


@login_required
def entry(request, pk):
    row = owned(request, pk)
    next_url = library_return(request)
    started_label = "nie pamiętam" if row.started_date_unknown else row.started
    form = Progress(request.POST if request.method == "POST" else None, instance=row)
    if request.method == "POST":
        with transaction.atomic():
            form.fields["folder"].queryset = form.fields["folder"].queryset.select_for_update()
            if form.is_valid():
                updated = form.save(commit=False)
                updated.save(update_fields=Progress.Meta.fields)
                messages.success(request, "Zapisano postęp.")
                if request.POST.get("action") == "return":
                    return redirect(next_url or reverse("library"))
                return redirect(entry_url(pk, next_url))
            # Template rendering can evaluate the folder choices after the transaction.
            form.fields["folder"].queryset = GameFolder.objects.filter(user=request.user)
    return screen(request, "entry", row.game.title, row=row, form=form, goal_form=GoalForm(),
                  next_url=next_url, started_label=started_label)


@login_required
@require_POST
def remove(request, pk):
    owned(request, pk).delete()
    return redirect(library_return(request) or reverse("library"))


@login_required
@require_POST
def goal(request, pk, action, goal_id=None):
    row = owned(request, pk)
    form = GoalForm()
    editing = None
    if action == "add":
        form = GoalForm(request.POST)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.entry = row
            obj.save()
            form = GoalForm()
    else:
        obj = get_object_or_404(Goal, pk=goal_id, entry=row)
        if action == "toggle":
            obj.set_done(request.POST.get("done") == "1")
        elif action == "delete":
            obj.delete()
        elif action == "edit":
            editing = GoalForm(request.POST, instance=obj)
            if editing.is_valid():
                editing.save()
                editing = None
        else:
            raise Http404
    next_url = library_return(request)
    started_label = "nie pamiętam" if row.started_date_unknown else row.started
    context = {"row": row, "goal_form": form, "editing": editing, "next_url": next_url}
    if request.headers.get("HX-Request") == "true":
        return render(request, "goals.html", context)
    if form.errors or editing:
        return screen(request, "entry", row.game.title, form=Progress(instance=row),
                      started_label=started_label, **context)
    return redirect(entry_url(pk, next_url))


@login_required
def statistics(request):
    rows = request.user.library.all()
    current = timezone.localdate().year
    years = sorted({current, *(value.year for value in rows.dates("finished", "year"))}, reverse=True)
    try:
        year = int(request.GET.get("year", current))
    except ValueError:
        year = current
    if year not in years:
        year = current
    completed = rows.filter(status__in=[Status.COMPLETED, Status.PERFECT], finished__year=year)
    month_rows = completed.order_by().annotate(month=ExtractMonth("finished")).values("month").annotate(amount=Count("pk"))
    month_counts = {item["month"]: item["amount"] for item in month_rows}
    counts = Counter(rows.order_by().values_list("status", flat=True))
    genres = Genre.objects.filter(game__entry__user=request.user).annotate(
        amount=Count("game__entry", filter=Q(game__entry__user=request.user), distinct=True)
    ).order_by("-amount", "name")[:5]
    data = rows.aggregate(total=Count("pk"), time=Sum("minutes"), avg=Avg("rating"))
    top_games = list(rows.filter(minutes__gt=0).select_related("game").order_by("-minutes", "pk")[:10])
    recent_games = rows.filter(
        Q(recent_rank__isnull=False)
        | Q(minutes_2weeks__gt=0)
        | Q(last_played_at__gte=timezone.now() - timedelta(days=14))
    ).select_related("game").order_by(*RECENT_ORDER)[:10]
    return screen(request, "stats", "Statystyki", year=year, years=years, completed=sum(month_counts.values()),
                  data=data, genres=genres, top_games=top_games, recent_games=recent_games,
                  top_max=top_games[0].minutes if top_games else 1,
                  chart_max=max(1, max(month_counts.values(), default=0)),
                  months=[(label, month_counts.get(index, 0)) for index, label in enumerate(
                      ("Sty", "Lut", "Mar", "Kwi", "Maj", "Cze", "Lip", "Sie", "Wrz", "Paź", "Lis", "Gru"), 1
                  )],
                  counts=[(label, counts[code]) for code, label in Status.choices])


@login_required
def profile(request):
    player = request.user
    summary = player.library.aggregate(
        total=Count("pk"),
        completed=Count("pk", filter=Q(status__in=[Status.COMPLETED, Status.PERFECT])),
        perfect=Count("pk", filter=Q(status=Status.PERFECT)),
        minutes=Sum("minutes"),
    )
    return screen(request, "profile", "Mój profil", player=player, summary=summary,
                  recent=player.library.select_related("game").filter(
                      Q(recent_rank__isnull=False) | Q(last_played_at__isnull=False)
                  ).order_by(*RECENT_ORDER)[:6], steam_id=player.steam_id)


@login_required
@require_http_methods(["GET", "POST"])
def profile_settings(request):
    if request.method == "POST":
        form = Profile(request.POST, request.FILES, instance=request.user)
        if form.is_valid():
            form.save(commit=False).save(update_fields=Profile.Meta.fields)
            return redirect("profile")
    else:
        form = Profile(instance=request.user)
    return screen(request, "profile_settings", "Ustawienia profilu", form=form)


def public_profile(request, username):
    player = get_object_or_404(User, username=username, public=True, is_active=True)
    favorites = entries_for(player).filter(favorite=True).order_by("-added", "-pk")
    return screen(request, "public", player.display_name,
                  player=player, pager=Paginator(favorites, 24).get_page(request.GET.get("page")), total=player.library.count())


@login_required
def steam_settings(request):
    return screen(request, "steam", "Konto Steam", steam_id=request.user.steam_id,
                  key_saved=steam.has_saved_api_key(request.user))


@login_required
@never_cache
@sensitive_post_parameters("api_key")
@require_http_methods(["GET", "POST"])
def steam_key(request):
    form = SteamKey()
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "clear":
            request.user.steam_api_key_encrypted = ""
            request.user.save(update_fields=["steam_api_key_encrypted"])
            messages.success(request, "Usunięto osobisty klucz Steam.")
            return redirect("steam_key")
        if action != "save":
            return HttpResponseBadRequest("Nieznana operacja.")
        form = SteamKey(request.POST)
        if form.is_valid():
            request.user.steam_api_key_encrypted = steam.encrypt_api_key(form.cleaned_data["api_key"])
            request.user.save(update_fields=["steam_api_key_encrypted"])
            messages.success(request, "Zapisano osobisty klucz Steam.")
            steam_sync.enqueue(request.user, manual=True)
            return redirect("steam_key")
    return screen(request, "steam_key", "Klucz Steam Web API", form=form,
                  key_saved=steam.has_saved_api_key(request.user))


@login_required
@require_POST
def steam_action(request, action, pk=None):
    row = owned(request, pk) if pk else None
    try:
        if action in ("library", "profile", "collection") and row is None:
            if not steam_sync.enqueue(request.user, manual=True):
                messages.error(request, "Połącz konto Steam i skonfiguruj klucz Web API.")
            return redirect({"profile": "profile", "library": "steam", "collection": "library"}[action])
        elif action == "metadata" and row:
            changed = steam.sync_game(row.game)
            messages.success(request, "Zaktualizowano dane gry." if changed else "Dane są aktualne.")
        elif action == "achievements" and row:
            added = steam.import_achievements(row)
            messages.success(request, f"Zsynchronizowano osiągnięcia. Nowe cele: {added}.")
        else:
            raise Http404
    except (steam.AchievementsUnavailable, steam.SteamRetry) as error:
        messages.info(request, str(error))
    except steam.SteamError as error:
        messages.error(request, str(error))
    return redirect(entry_url(pk, library_return(request))) if row else redirect("steam")


DEMO_GAMES = [
    (1245620, "Elden Ring", "RPG", Status.PLAYING),
    (367520, "Hollow Knight", "Metroidvania", Status.COMPLETED),
    (1145360, "Hades", "Roguelike", Status.PERFECT),
    (1091500, "Cyberpunk 2077", "RPG", Status.ON_HOLD),
    (413150, "Stardew Valley", "Symulacja", Status.PLAYING),
    (504230, "Celeste", "Platformowa", Status.WANT_TO_PLAY),
    (292030, "The Witcher 3: Wild Hunt", "RPG", Status.COMPLETED),
    (620, "Portal 2", "Logiczna", Status.PERFECT),
]


@require_POST
def demo_login(request):
    if not settings.DEMO:
        raise Http404
    if request.user.is_authenticated:
        return redirect("library")
    with transaction.atomic():
        user = User.objects.create_user(username=f"demo-{uuid4().hex[:12]}", first_name="Gracz demo")
        pc, _ = Platform.objects.get_or_create(name="PC")
        for index, (app_id, title, genre, status) in reversed(list(enumerate(DEMO_GAMES))):
            game, created = Game.objects.get_or_create(steam_app_id=app_id, defaults={"title": title, "cover_url": steam.header(app_id)})
            if created:
                game.genres.add(Genre.objects.get_or_create(name=genre)[0])
                game.platforms.add(pc)
            finished = date(timezone.localdate().year, min(index + 1, timezone.localdate().month), 1)
            row = Entry.objects.create(user=user, game=game, platform=pc, status=status,
                                       minutes=0 if status == Status.WANT_TO_PLAY else (index+1)*240,
                                       last_played_at=timezone.now() - timedelta(days=index) if status != Status.WANT_TO_PLAY else None,
                                       finished=finished if status in {Status.COMPLETED, Status.PERFECT} else None,
                                       rating=None if status == Status.WANT_TO_PLAY else 9, favorite=index in (1, 2, 7))
            for number, title in enumerate(("Odkryć pierwszy region", "Ukończyć główną fabułę", "Zebrać wszystkie znajdźki")):
                item = Goal.objects.create(entry=row, title=title)
                if number < index % 4:
                    item.set_done(True)
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return redirect("library")

@login_required
@never_cache
@require_POST
def steam_sync_step(request):
    result = steam_sync.run_step(request.user)
    if request.headers.get("Accept") == "application/json":
        return JsonResponse(result)
    return redirect("profile")
