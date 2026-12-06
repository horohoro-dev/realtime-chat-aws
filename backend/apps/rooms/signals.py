from django.contrib.auth.signals import user_logged_out
from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from apps.rooms.models import Membership
from apps.rooms.realtime import close_user_connections


@receiver(user_logged_out)
def close_connections_on_logout(**kwargs) -> None:
    user = kwargs["user"]
    if user is not None:
        close_user_connections(user.id)


@receiver(post_delete, sender=Membership)
def close_connections_on_membership_delete(**kwargs) -> None:
    membership: Membership = kwargs["instance"]
    user_id, room_id = membership.user_id, membership.room_id
    transaction.on_commit(lambda: close_user_connections(user_id, room_id))
