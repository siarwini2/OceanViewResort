# reservations/management/commands/expire_holds.py
#
#   python manage.py expire_holds
#
# Turns every pending online booking whose payment hold has run out into "expired".
# You do NOT have to schedule this for the site to behave: expired holds never block a room, and the
# staff pages tidy the status themselves. Schedule it (every 5 minutes is plenty) only if you want
# the status to change while nobody has a staff page open.
#   Windows Task Scheduler:  python manage.py expire_holds
#   Linux cron:              */5 * * * *  cd /path/to/project && python manage.py expire_holds
from django.core.management.base import BaseCommand

from reservations import holds


class Command(BaseCommand):
    help = "Expire online bookings whose payment was not verified before the hold ran out."

    def handle(self, *args, **options):
        count = holds.expire_stale_holds()
        self.stdout.write(self.style.SUCCESS(f"{count} booking(s) expired."))
