from django.core.management.base import BaseCommand

from accounts.models import User
from accounts.roles import ensure_role_groups


class Command(BaseCommand):
    help = "Create the role groups and re-sync every user's groups and flags from their role."

    def handle(self, *args, **options):
        ensure_role_groups()
        count = 0
        for user in User.objects.all():
            user.save()          # role is NOT changed, only groups / flags / verified email
            count += 1
        self.stdout.write(self.style.SUCCESS(f"Synced {count} users."))
