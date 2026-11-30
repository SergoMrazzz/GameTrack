# -*- coding: utf-8 -*-
"""Додає колаж обкладинок у банер бібліотеки GameTrack після патчу 0006."""

import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def replace_once(text, before, after, path):
    if after in text:
        return text
    if text.count(before) != 1:
        raise ValueError(f"{path}: не знайдено однозначного фрагмента {before[:80]!r}")
    return text.replace(before, after, 1)


def update_views(text, path):
    before = "@login_required\ndef library(request):"
    after = '''def library_showcase(rows, library_url):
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
def library(request):'''
    text = replace_once(text, before, after, path)
    before = '''    counts = Counter(base.order_by().values_list("status", flat=True))
    return screen(request, "library", "Moja biblioteka",'''
    after = '''    counts = Counter(base.order_by().values_list("status", flat=True))
    library_url = request.get_full_path()
    return screen(request, "library", "Moja biblioteka",'''
    text = replace_once(text, before, after, path)
    return replace_once(
        text,
        "                  library_url=request.get_full_path())",
        """                  library_url=library_url,
                  banner_showcase_games=library_showcase(rows, library_url))""",
        path,
    )


def update_template(text, path):
    before = '''<header class="hero"{% if page == "library" %} id="library-overview" data-library-user="{{ user.pk|unlocalize }}"{% endif %}>
<h1>{{ heading }}</h1>'''
    after = '''<header class="hero{% if banner_showcase_games %} library-banner-with-collage{% endif %}"{% if page == "library" %} id="library-overview" data-library-user="{{ user.pk|unlocalize }}"{% endif %}>
{% if page == "library" %}<div class="library-banner-copy">{% endif %}
<h1>{{ heading }}</h1>'''
    text = replace_once(text, before, after, path)
    before = '''{% if sync_job.message and not sync_job.active %}<p class="sync-result muted">{{ sync_job.message }}</p>{% endif %}
{% endif %}
{% if page == "catalog" %}'''
    after = '''{% if sync_job.message and not sync_job.active %}<p class="sync-result muted">{{ sync_job.message }}</p>{% endif %}
</div>
{% if banner_showcase_games %}
<div class="library-banner-collage" role="group" aria-label="Gry z bieżącego widoku biblioteki">
  {% for game in banner_showcase_games %}
  <a class="library-banner-strip" href="{{ game.url }}" data-library-link
     title="{{ game.title }}" aria-label="{{ game.title }}">
    {% if game.cover_url %}<img data-cover src="{{ game.cover_url }}" alt="" loading="lazy">{% endif %}
    <span class="library-banner-title" aria-hidden="true">{{ game.title }}</span>
  </a>
  {% endfor %}
</div>
{% endif %}
{% endif %}
{% if page == "catalog" %}'''
    return replace_once(text, before, after, path)


COLLAGE_CSS = '''/* Diagonal cover collage in the library banner. */
.gametrack .library-banner-copy { min-width: 0; }
.gametrack .library-banner-collage { display: none; }

@media (min-width: 800px) {
  .gametrack .library-banner-with-collage {
    --banner-padding: clamp(16px, 3vw, 30px);
    display: grid;
    grid-template-columns: minmax(0, 1.05fr) minmax(0, 1fr);
    align-items: center;
    column-gap: 12px;
    overflow: hidden;
  }
  .gametrack .library-banner-collage {
    display: grid;
    grid-auto-flow: column;
    grid-auto-columns: minmax(0, 1fr);
    align-self: stretch;
    gap: 7px;
    min-height: 152px;
    margin-block: calc(0px - var(--banner-padding));
    margin-inline-end: calc(0px - var(--banner-padding));
    padding-inline: 36px 28px;
    mask-image: linear-gradient(90deg, transparent, #000 23%, #000);
  }
  .gametrack .library-banner-strip {
    position: relative;
    isolation: isolate;
    min-width: 0;
    overflow: hidden;
    transform: skewX(-16deg);
    border-inline: 1px solid #ad93ff50;
    background: radial-gradient(ellipse at 50% 22%, #4c3b70, #28213b 72%);
    text-decoration: none;
  }
  .gametrack .library-banner-strip img {
    position: absolute;
    inset-block: 0;
    left: -48px;
    width: calc(100% + 96px);
    height: 100%;
    object-fit: cover;
    transform: skewX(16deg);
    filter: brightness(.84) saturate(.9);
    transition: transform .2s ease, filter .2s ease;
  }
  .gametrack .library-banner-strip:is(:hover, :focus-visible) img {
    transform: skewX(16deg) scale(1.04);
    filter: brightness(1) saturate(1);
  }
  .gametrack .library-banner-strip:focus-visible { outline-offset: -3px; }
  .gametrack .library-banner-title {
    position: absolute;
    inset: auto 10px 14px;
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    overflow: hidden;
    overflow-wrap: anywhere;
    padding: 5px 7px;
    border-radius: 6px;
    background: #171423ec;
    color: var(--gt-text);
    font-size: .8rem;
    font-weight: 650;
    text-align: center;
    transform: skewX(16deg);
    transition: opacity .18s ease;
  }
  .gametrack .library-banner-strip:not(:hover, :focus-visible) img:not([hidden]) + .library-banner-title {
    opacity: 0;
  }
}

@media (prefers-reduced-motion: reduce) {
  .gametrack .library-banner-strip img, .gametrack .library-banner-title { transition: none; }
  .gametrack .library-banner-strip:is(:hover, :focus-visible) img { transform: skewX(16deg); }
}
'''


def update_css(text, path):
    if COLLAGE_CSS in text:
        return text
    return text.rstrip() + "\n\n" + COLLAGE_CSS


def stage(path, data):
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
        temporary.chmod(path.stat().st_mode & 0o777)
    except OSError:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        raise
    return temporary


def apply(changes):
    staged, installed, temporary_files = [], [], []
    try:
        for path, original, updated in changes:
            backup = stage(path, original)
            temporary_files.append(backup)
            candidate = stage(path, updated)
            temporary_files.append(candidate)
            staged.append((path, backup, candidate))
        for path, backup, candidate in staged:
            os.replace(candidate, path)
            installed.append((path, backup))
    except OSError:
        for path, backup in reversed(installed):
            os.replace(backup, path)
        raise
    finally:
        for temporary in temporary_files:
            temporary.unlink(missing_ok=True)


def main():
    if not Path("manage.py").is_file():
        raise ValueError("Запусти скрипт із кореня GameTrack, де лежить manage.py.")
    changes = []
    for name, update in (
        ("tracker/views.py", update_views),
        ("templates/screen.html", update_template),
        ("tracker/static/tracker/theme.css", update_css),
    ):
        path = Path(name)
        original = path.read_bytes()
        source = original.decode("utf-8-sig").replace("\r\n", "\n")
        updated = update(source, path)
        if updated == source:
            continue
        if path.suffix == ".py":
            compile(updated, name, "exec")
        newline = "\r\n" if b"\r\n" in original else "\n"
        encoding = "utf-8-sig" if original.startswith(b"\xef\xbb\xbf") else "utf-8"
        changes.append((path, original, updated.replace("\n", newline).encode(encoding)))
    apply(changes)
    print(f"Оновлено файлів: {len(changes)}")
    for path, _, _ in changes:
        print(path)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, SyntaxError) as error:
        raise SystemExit(f"Оновлення не застосовано: {error}") from None