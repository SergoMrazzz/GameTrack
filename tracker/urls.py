import re

from allauth.socialaccount.helpers import render_authentication_error
from allauth.socialaccount.providers.openid.provider import OpenIDProvider
from allauth.socialaccount.providers.openid.utils import DBOpenIDStore, JSONSafeSession
from openid.consumer.consumer import Consumer, GenericConsumer
from openid.consumer.discover import DiscoveryFailure
from allauth.socialaccount.providers.steam.provider import STEAM_OPENID_URL, SteamOpenIDProvider, extract_steam_id
from allauth.socialaccount.providers.steam.views import SteamOpenIDCallbackView, SteamOpenIDLoginView
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import HttpResponseBadRequest, HttpResponseRedirect
from django.shortcuts import redirect
from django.urls import include, path, reverse
from requests import RequestException

from . import steam, views


class DirectSteamConsumer(GenericConsumer):
    def _getAssociation(self, endpoint):
        # Skip optional associate requests. The callback still verifies the signature and nonce.
        return None


def steam_client(request):
    return Consumer(JSONSafeSession(request.session), DBOpenIDStore(), consumer_class=DirectSteamConsumer)


class GameTrackSteamProvider(SteamOpenIDProvider):
    def redirect(self, request, process, next_url=None, data=None, **kwargs):
        try:
            auth = steam_client(request).begin(STEAM_OPENID_URL)
        except (DiscoveryFailure, UnicodeDecodeError) as error:
            return render_authentication_error(request, self, exception=error)
        self.stash_redirect_state(request, process, next_url, data, **kwargs)
        callback = request.build_absolute_uri(reverse("steam_callback"))
        return HttpResponseRedirect(auth.redirectURL(self.get_realm(request), callback))
    def sociallogin_from_response(self, request, response):
        steam_id = extract_steam_id(response.identity_url)
        response._extra = steam.player_profile(steam_id, request.user)
        return OpenIDProvider.sociallogin_from_response(self, request, response)

    def extract_common_fields(self, response):
        return {"username": response._extra.get("personaname") or response._extra["steamid"]}


class SteamLogin(SteamOpenIDLoginView):
    def get_provider(self):
        return GameTrackSteamProvider(self.request)


class SteamCallback(SteamOpenIDCallbackView):
    def get_client(self, provider, endpoint):
        return steam_client(self.request)
    http_method_names = ["get", "head", "options"]
    provider_class = GameTrackSteamProvider

    def get(self, request):
        data = request.GET
        if data.get("openid.mode") == "id_res":
            identity = data.get("openid.identity", "")
            if (data.get("openid.op_endpoint") != "https://steamcommunity.com/openid/login"
                    or data.get("openid.claimed_id") != identity
                    or not re.fullmatch(r"https://steamcommunity\.com/openid/id/[0-9]{17}", identity)):
                return HttpResponseBadRequest("Nieprawidłowa odpowiedź Steam.")
        try:
            return super().get(request)
        except RequestException:
            return redirect("steam" if request.user.is_authenticated else "account_login")


urlpatterns = [
    path("", views.library, name="library"),
    path("biblioteka/przenies/", views.bulk_move, name="bulk_move"),
    path("biblioteka/foldery/nowy/", views.manage_folder, name="folder_new"),
    path("biblioteka/foldery/<int:pk>/", views.manage_folder, name="folder_edit"),
    path("biblioteka/synchronizuj/", views.steam_action, {"action": "collection"}, name="library_sync"),
    path("demo/", views.demo_login, name="demo"),
    path("katalog/", views.catalog, name="catalog"),
    path("katalog/dodaj/", views.manual, name="manual"),
    path("katalog/<int:pk>/dodaj/", views.catalog_add, name="catalog_add"),
    path("gra/<int:pk>/", views.entry, name="entry"),
    path("gra/<int:pk>/usun/", views.remove, name="remove"),
    path("gra/<int:pk>/cel/dodaj/", views.goal, {"action": "add"}, name="goal_add"),
    path("gra/<int:pk>/cel/<int:goal_id>/<str:action>/", views.goal, name="goal"),
    path("gra/<int:pk>/steam/<str:action>/", views.steam_action, name="steam_game"),
    path("statystyki/", views.statistics, name="stats"),
    path("profil/", views.profile, name="profile"),
    path("profil/ustawienia/", views.profile_settings, name="profile_settings"),
    path("profil/synchronizuj/", views.steam_action, {"action": "profile"}, name="profile_sync"),
    path("steam/synchronizacja/krok/", views.steam_sync_step, name="steam_sync_step"),
    path("gracz/<str:username>/", views.public_profile, name="public"),
    path("steam/", views.steam_settings, name="steam"),
    path("steam/klucz/", views.steam_key, name="steam_key"),
    path("steam/<str:action>/", views.steam_action, name="steam_action"),
    path("konto/", include("allauth.account.urls")),
    path("konto/polaczenia/", include("allauth.socialaccount.urls")),
    path("konto/steam/login/", SteamLogin.as_view(), name="steam_login"),
    path("konto/steam/callback/", SteamCallback.as_view(), name="steam_callback"),
    path("admin/", admin.site.urls),
]
if settings.DEBUG and settings.STORAGES["default"]["BACKEND"].endswith("FileSystemStorage"):
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
