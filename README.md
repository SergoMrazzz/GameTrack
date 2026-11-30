# 🎮 GameTrack

**GameTrack** is a modern dark-themed Django web application for tracking your video game library, completion progress, custom checklists, and Steam statistics.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.x-092E20?style=for-the-badge&logo=django&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?style=for-the-badge&logo=sqlite&logoColor=white)
![Steam API](https://img.shields.io/badge/Steam_Web_API-000000?style=for-the-badge&logo=steam&logoColor=white)

---

## ✨ Key Features

- **Library Management:** Organize games by status (*Want to Play*, *Playing*, *On Hold*, *Completed*, *100%*, *Dropped*), platform, genre, personal rating, playtime, and notes.
- **Steam OpenID & Web API Integration:**
  - Sign in or link your Steam account via **Steam OpenID**.
  - Import your owned library, recent playtime (`GetRecentlyPlayedGames`), cover art, and achievement progress (`GetPlayerAchievements`).
  - **Per-User Encrypted API Keys:** Each user can securely store, update, or remove their personal Steam Web API key directly from the UI (encrypted at rest using `cryptography.fernet` derived from `DJANGO_SECRET_KEY`), with optional server-level `STEAM_API_KEY` fallback.
- **Interactive Goal Checklists:** Track game-specific goals and imported Steam achievements with instant UI updates and full HTML form fallback without external CDN dependencies.
- **Analytics & Profile Dashboard:** View yearly completion charts, top genres, most played games by hours, recently launched titles, and a customizable user profile.
- **Demo Mode:** Try out the interface locally without creating an account.

---

## 🛠️ Tech Stack

- **Backend:** Python 3.12, Django, `django-allauth` (Steam OpenID), `requests`, `cryptography`, `whitenoise`
- **Frontend:** Server-rendered Django Templates, custom dark purple-graphite CSS (`theme.css`), vanilla JavaScript (`ui.js`) — zero runtime CDN dependency
- **Database:** SQLite (default local setup)

---

## 🚀 Local Setup

1. **Clone the repository:**

```bash
git clone https://github.com/SergoMrazzz/GameTrack.git
cd GameTrack
```

2. **Create and activate a virtual environment (Windows PowerShell):**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

3. **Install dependencies:**

```powershell
python -m pip install -r requirements.txt
```

4. **Set environment variables (PowerShell):**

```powershell
$env:DJANGO_SECRET_KEY="your-stable-random-secret-key"
$env:STEAM_API_KEY="your-optional-server-fallback-key"
```

5. **Run database migrations and start the server:**

```powershell
python manage.py migrate
python manage.py runserver
```

6. Open `[http://127.0.0.1:8000/](http://127.0.0.1:8000/)` in your browser.

---

## 🔐 Steam Integration Notes

- To import games and achievements, your Steam profile and **Game details** privacy setting must be set to **Public**.
- You can obtain a Steam Web API key at [steamcommunity.com/dev/apikey](https://steamcommunity.com/dev/apikey) and save it inside the app under **Steam → Dodaj klucz**.
