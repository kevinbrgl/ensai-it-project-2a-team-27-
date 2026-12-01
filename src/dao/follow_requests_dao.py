"""Store pending follow requests in the current request transaction."""

from datetime import datetime

from psycopg2 import Error as DBError
from psycopg2.errors import (
    CheckViolation,
    ForeignKeyViolation,
    UniqueViolation,
)
from psycopg2.extras import RealDictCursor

from src.models.users import User
from src.utils.exceptions import (
    DAOError,
    FollowRequestAlreadyExistsError,
    FollowRequestNotFoundError,
    SelfFollowError,
    UserNotFoundError,
)


class FollowRequestDAO:
    """Manage pending requests and transfer approvals into user_follows."""

    def __init__(self, cursor: RealDictCursor) -> None:
        """Share the account transaction's cursor."""
        self.cur = cursor

    def create(self, requester_id: int, target_id: int) -> None:
        """Record a request for the target to approve."""
        try:
            self.cur.execute(
                """
                INSERT INTO follow_requests (requester_id, target_id)
                VALUES (%s, %s)
                """,
                (requester_id, target_id),
            )
        except UniqueViolation as exc:
            raise FollowRequestAlreadyExistsError from exc
        except ForeignKeyViolation as exc:
            raise UserNotFoundError(user_id=target_id) from exc
        except CheckViolation as exc:
            raise SelfFollowError from exc
        except DBError as exc:
            raise DAOError from exc

    def exists(self, requester_id: int, target_id: int) -> bool:
        """Check whether the specified request is pending."""
        try:
            self.cur.execute(
                """
                SELECT 1 FROM follow_requests
                WHERE requester_id = %s AND target_id = %s
                """,
                (requester_id, target_id),
            )
            return self.cur.fetchone() is not None
        except DBError as exc:
            raise DAOError from exc

    def delete(self, requester_id: int, target_id: int) -> None:
        """Cancel or decline a pending request."""
        try:
            self.cur.execute(
                """
                DELETE FROM follow_requests
                WHERE requester_id = %s AND target_id = %s
                """,
                (requester_id, target_id),
            )
        except DBError as exc:
            raise DAOError from exc
        if not self.cur.rowcount:
            raise FollowRequestNotFoundError

    def list_incoming(self, target_id: int) -> list[tuple[User, datetime]]:
        """List incoming requests with the other reader, newest first."""
        try:
            self.cur.execute(
                """
                SELECT u.id_user, u.username, u.email, u.password_hash,
                       u.bio, u.profile_picture, u.profile_visibility,
                       r.created_at
                FROM follow_requests r
                JOIN users u ON u.id_user = r.requester_id
                WHERE r.target_id = %s
                ORDER BY r.created_at DESC, u.id_user
                """,
                (target_id,),
            )
            return [(User(**row), row["created_at"]) for row in self.cur]
        except DBError as exc:
            raise DAOError from exc

    def list_outgoing(self, requester_id: int) -> list[tuple[User, datetime]]:
        """List outgoing requests with the other reader, newest first."""
        try:
            self.cur.execute(
                """
                SELECT u.id_user, u.username, u.email, u.password_hash,
                       u.bio, u.profile_picture, u.profile_visibility,
                       r.created_at
                FROM follow_requests r
                JOIN users u ON u.id_user = r.target_id
                WHERE r.requester_id = %s
                ORDER BY r.created_at DESC, u.id_user
                """,
                (requester_id,),
            )
            return [(User(**row), row["created_at"]) for row in self.cur]
        except DBError as exc:
            raise DAOError from exc

    def accept(self, requester_id: int, target_id: int) -> None:
        """Consume a pending request and grant the requester access."""
        try:
            self.cur.execute(
                """
                DELETE FROM follow_requests
                WHERE requester_id = %s AND target_id = %s
                RETURNING requester_id
                """,
                (requester_id, target_id),
            )
            if self.cur.fetchone() is None:
                raise FollowRequestNotFoundError
            self.cur.execute(
                """
                INSERT INTO user_follows (follower_id, following_id)
                VALUES (%s, %s) ON CONFLICT DO NOTHING
                """,
                (requester_id, target_id),
            )
        except DBError as exc:
            raise DAOError from exc

    def accept_all(self, target_id: int) -> int:
        """Approve and count every pending request for this reader."""
        try:
            self.cur.execute(
                """
                WITH moved AS (
                    DELETE FROM follow_requests WHERE target_id = %s
                    RETURNING requester_id, target_id
                ), approved AS (
                    INSERT INTO user_follows (follower_id, following_id)
                    SELECT requester_id, target_id FROM moved
                    ON CONFLICT DO NOTHING
                )
                SELECT COUNT(*) AS count FROM moved
                """,
                (target_id,),
            )
            return self.cur.fetchall()[0]["count"]
        except DBError as exc:
            raise DAOError from exc
