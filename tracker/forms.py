from django import forms
from django.utils import timezone

from .models import Entry, Game, GameFolder, Goal, Platform, Status, User


def image_limit(image):
    if image and image.size > 4 * 1024 * 1024:
        raise forms.ValidationError("Obraz może mieć do 4 MB.")
    return image


class ManualGame(forms.ModelForm):
    platform = forms.ModelChoiceField(queryset=Platform.objects.order_by("name"), label="Platforma", required=False)

    class Meta:
        model = Game
        fields = ["title", "description", "developer", "release_date", "cover", "genres"]
        labels = dict(title="Tytuł", description="Opis", developer="Producent", release_date="Data wydania",
                      cover="Okładka", genres="Gatunki")
        widgets = {"release_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def clean_cover(self):
        return image_limit(self.cleaned_data.get("cover"))


class Progress(forms.ModelForm):
    class Meta:
        model = Entry
        fields = ["status", "folder", "platform", "rating", "minutes", "started",
                  "started_date_unknown", "finished", "favorite", "notes"]
        labels = dict(status="Status", platform="Platforma", rating="Ocena (1–10)", minutes="Czas gry (min)",
                      folder="Folder", started="Rozpoczęto", started_date_unknown="Nie pamiętam, kiedy zacząłem",
                      finished="Ukończenie", favorite="Ulubiona", notes="Notatki")
        widgets = {field: forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d") for field in ("started", "finished")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["folder"].queryset = GameFolder.objects.filter(user_id=self.instance.user_id)
        self.fields["folder"].empty_label = "Bez folderu"
        self.fields["started"].disabled = bool(self["started_date_unknown"].value())

    def clean(self):
        data = super().clean()
        today, status = timezone.localdate(), data.get("status")
        if data.get("started_date_unknown"):
            data["started"] = None
        elif status == Status.PLAYING and not data.get("started"):
            data["started"] = today
        if status in {Status.COMPLETED, Status.PERFECT} and not data.get("finished"):
            data["finished"] = today
        if data.get("started") and data.get("finished") and data["finished"] < data["started"]:
            self.add_error("finished", "Ukończenie nie może poprzedzać rozpoczęcia.")
        return data


class FolderName(forms.Form):
    name = forms.CharField(label="Nazwa folderu", max_length=80)


class BulkMove(forms.Form):
    status = forms.ChoiceField(choices=[("", "Bez zmian"), *Status.choices], required=False)
    folder = forms.ChoiceField(required=False)

    def __init__(self, *args, folders, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["folder"].choices = [
            ("", "Bez zmian"), ("none", "Usuń z folderu"),
            *((str(item.pk), item.name) for item in folders),
        ]


class GoalForm(forms.ModelForm):
    class Meta:
        model = Goal
        fields = ["title", "description"]
        labels = dict(title="Nazwa celu", description="Opis")
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}


class SteamKey(forms.Form):
    api_key = forms.RegexField(
        regex=r"\A[0-9a-fA-F]{32}\Z",
        max_length=32,
        label="Klucz Steam Web API",
        widget=forms.PasswordInput(render_value=False, attrs={
            "autocomplete": "new-password", "spellcheck": "false",
            "autocapitalize": "none",
        }),
        error_messages={"invalid": "Wpisz 32 znaki szesnastkowe."},
    )


class Profile(forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "avatar", "public"]
        labels = dict(first_name="Nazwa wyświetlana", avatar="Awatar", public="Pokaż profil publicznie")
        help_texts = {"first_name": "Puste pole pozwala wyświetlać zapisany pseudonim Steam."}

    def clean_avatar(self):
        return image_limit(self.cleaned_data.get("avatar"))
