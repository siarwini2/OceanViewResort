import os
from django.core.management.base import BaseCommand
from accounts.models import User


class Command(BaseCommand):
    help = "Create the single built-in admin account if it doesn't exist."

    def handle(self, *args, **options):
        if User.objects.filter(role=User.Role.ADMIN).exists():
            self.stdout.write("Admin already exists, nothing to do.")
            return
        User.objects.create_user(
            username=os.environ.get("SEED_ADMIN_USERNAME", "admin"),
            email=os.environ.get("SEED_ADMIN_EMAIL", "arwingonzales7@gmail.com"),
            password=os.environ["SEED_ADMIN_PASSWORD"],
            role=User.Role.ADMIN,
        )
        self.stdout.write(self.style.SUCCESS("Admin account created."))