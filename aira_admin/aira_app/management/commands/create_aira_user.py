import getpass

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = (
        "Create (or reset the password of) a login. "
        "--admin gives access to the admin panel; without it the user can only use the AIRA kiosk chat."
    )

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("--admin", action="store_true", help="Admin panel access")
        parser.add_argument("--password", help="Password (prompted if omitted)")

    def handle(self, *args, **opts):
        User = get_user_model()
        password = opts["password"]
        if not password:
            password = getpass.getpass("Password: ")
            if password != getpass.getpass("Password (again): "):
                raise CommandError("Passwords do not match.")
        if len(password) < 4:
            raise CommandError("Password is too short.")
        user, created = User.objects.get_or_create(username=opts["username"])
        user.set_password(password)
        user.is_staff = user.is_superuser = bool(opts["admin"])
        user.save()
        role = "admin" if opts["admin"] else "kiosk user"
        self.stdout.write(self.style.SUCCESS(f"{'Created' if created else 'Updated'} {role} '{user.username}'."))
