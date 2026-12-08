from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _create_role_groups(sender, **kwargs):
    from .roles import ensure_role_groups

    ensure_role_groups()


class AccountsConfig(AppConfig):
    name = 'accounts'

    def ready(self):
        # after `migrate`, make sure the Staff and Guest groups exist with their permissions
        post_migrate.connect(_create_role_groups, sender=self)
