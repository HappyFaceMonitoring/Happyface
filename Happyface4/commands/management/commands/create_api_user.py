import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Create an API user from environment variables; an existing user is left unchanged."

    def add_arguments(self, parser):
        parser.add_argument(
            "--username-env",
            required=True,
            help="Name of the environment variable containing the username",
        )
        parser.add_argument(
            "--password-env",
            required=True,
            help="Name of the environment variable containing the password",
        )

    def handle(self, *args, **options):
        username = os.environ.get(options["username_env"])
        password = os.environ.get(options["password_env"])

        if not username or not password:
            self.stdout.write(
                self.style.WARNING(
                    f"Skipping API user: {options['username_env']} or "
                    f"{options['password_env']} not set"
                )
            )
            return

        User = get_user_model()
        if User.objects.filter(username=username).exists():
            self.stdout.write(f"API user '{username}' already exists")
        else:
            User.objects.create_user(username=username, password=password)
            self.stdout.write(self.style.SUCCESS(f"Created API user '{username}'"))
