"""AuthController: login and account data (FR1)."""
from ..errors import CpmsError
from ..models import Notification, User, create_user
from ..repositories.interfaces import IUnitOfWork, IUserRepository
from ..services.interfaces import DirectoryRecord, IAuthenticator
from ..services.support import AuditTrail, Notifier


class LoginError(CpmsError):
    """Wrong e-mail or password. The message never says which one."""


class AuthController:
    def __init__(
        self,
        authenticator: IAuthenticator,
        users: IUserRepository,
        notifier: Notifier,
        audit: AuditTrail,
        work: IUnitOfWork,
    ) -> None:
        self._authenticator = authenticator
        self._users = users
        self._notifier = notifier
        self._audit = audit
        self._work = work

    def login(self, email: str, password: str) -> User:
        record = self._authenticator.authenticate(email, password)
        if record is None:
            self._audit.record("LOGIN_FAILED", email.strip()[:100] or "-", "Wrong credentials")
            raise LoginError("Wrong e-mail or password.")
        return self.get_or_create_user(record)

    def get_or_create_user(self, record: DirectoryRecord) -> User:
        """The CPMS account of a directory person, created at the first login (A1)."""
        with self._work.transaction():
            user = self._users.find_by_email(record.email)
            if user is None:
                user = create_user(
                    record.role,
                    name=record.name,
                    email=record.email,
                    phone=record.phone,
                    university_id=record.university_id,
                )
                self._users.save(user)
        return user

    def find_user(self, user_id: str | None) -> User | None:
        return self._users.find_by_id(user_id) if user_id else None

    def update_contact(self, user_id: str, contact_email: str, phone: str) -> None:
        with self._work.transaction():
            user = self._users.find_by_id(user_id)
            user.update_contact(contact_email, phone)
            self._users.save(user)

    def count_unread(self, user_id: str) -> int:
        return self._notifier.count_unread(user_id)

    def read_inbox(self, user_id: str) -> list[Notification]:
        """Return the inbox and mark everything in it as read."""
        inbox = self._notifier.get_inbox(user_id)
        self._notifier.mark_all_read(user_id)
        return inbox
