GameTrack
Потрібен Python 3.12.

Linux / macOS
  python3 -m venv .venv
  source .venv/bin/activate

Windows PowerShell
  py -3.12 -m venv .venv
  .venv\Scripts\Activate.ps1

Далі в активованому середовищі
  python -m pip install -r requirements.txt
  python manage.py migrate
  python manage.py runserver

Відкрийте http://127.0.0.1:8000/ і натисніть Otwórz wersję demo.
Для звичайного акаунта натисніть Załóż konto.
Адмін створюється командою python manage.py createsuperuser.
Його панель доступна за адресою /admin/.
Стилі, системні шрифти, чекліст і графік працюють без CDN.
За вимкненого JavaScript чекліст використовує звичайні HTML-форми.
Для онлайн-обкладинок передбачено локальний фон-заповнювач.

Steam
Steam OpenID працює окремо від ключа Steam Web API.
У Steam → Dodaj klucz можна зберегти, замінити або видалити свій ключ.
Запити використовують особистий ключ. STEAM_API_KEY із середовища
використовується, коли особистий ключ відсутній.
Для реальних ключів установіть сталий випадковий DJANGO_SECRET_KEY
до першого збереження. Ключі в БД зашифровано на його основі.
Під час ротації можна додати попередній секрет у змінну
DJANGO_SECRET_KEY_FALLBACKS. Значення розділяються комами.
Перед вилученням старого секрету користувачі мають повторно зберегти свої ключі.
Для імпорту профіль Steam і подробиці ігор мають бути публічними.
Метадані оновлюються на картці гри або через Django Admin.
Поточна версія показує обкладинки Steam за URL. Завантажені
користувачами обкладинки й аватари можуть зберігатися в Azure Blob.

Хмара
DATABASE_URL приймає PostgreSQL URL з sslmode=require.
Для Azure Blob задайте AZURE_STORAGE_CONNECTION_STRING
і AZURE_STORAGE_CONTAINER. Задайте DJANGO_DEBUG=0,
DJANGO_SECRET_KEY, DJANGO_ALLOWED_HOSTS і DJANGO_CSRF_TRUSTED_ORIGINS
(довірені HTTPS-джерела через пробіл). Зберіть статику командою
python manage.py collectstatic --noinput і застосуйте міграції.
Стартова команда для Azure App Service
  gunicorn wsgi:application --bind 0.0.0.0:8000 --timeout 90

ANALIZ-PDF.txt містить карту розділів вихідної специфікації.

Профіль і синхронізація Steam
На /profil/ доступні аватар, підсумки бібліотеки та швидка синхронізація.
/profil/ustawienia/ містить редагування профілю, пароль і налаштування Steam.
Власне відображуване ім’я й завантажений аватар мають пріоритет.
Без API-ключа дані беруться з публічного профілю Steam, коли він їх віддає.
Steam OpenID підтверджує SteamID. Нік та аватар залежать від доступності Steam.

Вхід через Steam, прив’язка або збереження API-ключа ставлять імпорт у чергу.
Відкрита сторінка GameTrack обробляє чергу автоматично. Стан збережено в БД.
Щоб черга працювала навіть без відкритої сторінки, запустіть у другому терміналі
  python manage.py sync_steam --watch
Статус нових ігор — Gram за наявності ігрового часу, інакше Chcę zagrać.
Особисті статуси наявних записів зберігаються. Завершення гри Steam не передає.
Ігри без доступного списку досягнень враховуються у звіті синхронізації.

Aktywność Steam
Biblioteka pozwala filtrować i sortować ostatnio uruchamiane gry.
Łączny czas i czas z dwóch tygodni są wyświetlane w godzinach.
Datę zapisujemy, gdy Steam przesyła rtime_last_played. Bez daty
używany jest porządek z ostatniej dostępnej listy Steam.
Wynik procentowy pochodzi z ostatniego odczytu osiągnięć Steam.
