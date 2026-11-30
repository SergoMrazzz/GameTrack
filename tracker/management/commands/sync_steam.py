from time import sleep

from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from tracker.models import SteamSync
from tracker.steam_sync import ACTIVE, run_step


class Command(BaseCommand):
    help = "Process queued Steam sync steps. Use --watch to continue without an open browser."

    def add_arguments(self, parser):
        parser.add_argument("--watch", action="store_true")

    def handle(self, *args, watch=False, **options):
        while True:
            now = timezone.now()
            jobs = SteamSync.objects.select_related("user").filter(phase__in=ACTIVE, due_at__lte=now).filter(
                Q(lease_until__isnull=True) | Q(lease_until__lte=now)
            ).order_by("due_at")[:20]
            for job in jobs:
                run_step(job.user)
            if not watch:
                break
            sleep(1)
