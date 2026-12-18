"""Cross-cutting services: access control, audit trail and notifications."""
from dataclasses import replace

from ..errors import AuthorizationError
from ..models import (
    AuditLogEntry,
    Channel,
    Delivery,
    Notification,
    Permission,
    UniversityMember,
    User,
    UserRole,
)
from ..repositories.interfaces import (
    IAuditLogRepository,
    IDeliveryRepository,
    INotificationRepository,
    IUnitOfWork,
    IUserRepository,
)
from .interfaces import Clock, INotificationService

SYSTEM_ACTOR = "SYSTEM"


class AccessPolicy:
    """Checks every controller action against the permissions of the user's role."""

    def __init__(self, users: IUserRepository) -> None:
        self._users = users

    def authorize(self, user_id: str, permission: Permission) -> User:
        user = self._users.find_by_id(user_id)
        if user is None or not user.has_permission(permission):
            raise AuthorizationError("You are not authorised to perform this action.")
        return user

    def authorize_member(self, member_id: str) -> UniversityMember:
        return self.authorize(member_id, Permission.USE_MEMBER_SERVICES)


class AuditTrail:
    """Writes the hash-chained audit log and checks that nobody changed it."""

    def __init__(self, entries: IAuditLogRepository, work: IUnitOfWork, clock: Clock) -> None:
        self._entries = entries
        self._work = work
        self._clock = clock

    def record(self, action: str, performed_by: str, details: str) -> None:
        with self._work.transaction():
            last = self._entries.find_last()
            self._entries.append(
                AuditLogEntry(
                    sequence=last.sequence + 1 if last else 1,
                    action=action,
                    performed_by=performed_by,
                    timestamp=self._clock.now(),
                    details=details,
                    previous_hash=last.entry_hash if last else AuditLogEntry.GENESIS_HASH,
                )
            )

    def get_entries(self) -> list[AuditLogEntry]:
        """Newest first."""
        return self._entries.find_all()[::-1]

    def is_intact(self) -> bool:
        previous = None
        for entry in self._entries.find_all():
            if not entry.follows(previous):
                return False
            previous = entry
        return True


class Notifier:
    """Informs people in the app and through the external e-mail/SMS service.

    A failed delivery never breaks the business operation: it is stored and
    retried by the daily job (UC-02, exception E2).
    """

    INBOX_SIZE = 50

    def __init__(
        self,
        notifications: INotificationRepository,
        deliveries: IDeliveryRepository,
        users: IUserRepository,
        service: INotificationService,
        clock: Clock,
    ) -> None:
        self._notifications = notifications
        self._deliveries = deliveries
        self._users = users
        self._service = service
        self._clock = clock

    def notify_user(self, user_id: str, message: str) -> None:
        user = self._users.find_by_id(user_id)
        self._notifications.add(Notification(user_id, message, self._clock.now()))
        self._deliver(user.contact_email, Channel.EMAIL, message)

    def notify_role(self, role: UserRole, message: str) -> None:
        for user in self._users.find_by_role(role):
            self.notify_user(user.user_id, message)

    def send_sms(self, phone: str, message: str) -> None:
        self._deliver(phone, Channel.SMS, message)

    def retry_failed(self) -> int:
        """Send queued messages again; returns how many went through."""
        sent = 0
        for delivery in self._deliveries.find_undelivered():
            if self._service.send(delivery.recipient, delivery.channel, delivery.message):
                self._deliveries.save(replace(delivery, is_delivered=True))
                sent += 1
        return sent

    def get_inbox(self, user_id: str) -> list[Notification]:
        return self._notifications.find_by_user(user_id, self.INBOX_SIZE)

    def count_unread(self, user_id: str) -> int:
        return self._notifications.count_unread(user_id)

    def mark_all_read(self, user_id: str) -> None:
        self._notifications.mark_all_read(user_id)

    def get_outbox(self) -> list[Delivery]:
        return self._deliveries.find_recent(100)

    def _deliver(self, recipient: str, channel: Channel, message: str) -> None:
        is_delivered = self._service.send(recipient, channel, message)
        self._deliveries.save(
            Delivery(recipient, channel, message, self._clock.now(), is_delivered)
        )
