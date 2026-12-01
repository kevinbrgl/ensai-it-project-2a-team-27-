"""Exercise follow requests against the rolled-back PostgreSQL transaction."""

from datetime import datetime

import pytest
from psycopg2.extras import RealDictCursor

from src.dao.users_dao import UserDAO
from src.models.users import UserCreate
from src.utils.exceptions import (
    FollowRequestAlreadyExistsError,
    FollowRequestNotFoundError,
    SelfFollowError,
    UserNotFoundError,
)

UNKNOWN_ID = 999_999_999
REQUEST_COUNT = 2


@pytest.fixture
def readers(user_dao: UserDAO) -> tuple[int, int, int]:
    """Create three readers in the test transaction.

    Parameters
    ----------
    user_dao : UserDAO
        Account DAO bound to the test transaction.

    Returns
    -------
    tuple[int, int, int]
        The three database-generated reader IDs.

    """

    def create(name: str) -> int:
        return user_dao.create(
            UserCreate(
                username=name,
                email=f"{name}@ensai.fr",
                password_hash="hash",
            ),
        ).id_user

    return (
        create("request_alice"),
        create("request_bob"),
        create("request_carol"),
    )


def test_create_and_duplicate(
    user_dao: UserDAO, readers: tuple[int, int, int],
) -> None:
    """Store a request once and map duplicate pairs to a domain error.

    Parameters
    ----------
    user_dao : UserDAO
        Account DAO bound to the test transaction.
    readers : tuple[int, int, int]
        IDs of the three test readers.

    """
    a, b, _ = readers
    user_dao.create_follow_request(a, b)
    assert user_dao.follow_request_exists(a, b)
    with pytest.raises(FollowRequestAlreadyExistsError):
        user_dao.create_follow_request(a, b)


@pytest.mark.parametrize("unknown", [False, True])
def test_invalid_target(
    user_dao: UserDAO, readers: tuple[int, int, int], *, unknown: bool,
) -> None:
    """Translate foreign key and self-request constraint failures.

    Parameters
    ----------
    user_dao : UserDAO
        Account DAO bound to the test transaction.
    readers : tuple[int, int, int]
        IDs of the three test readers.
    unknown : bool
        Whether to use an unknown target ID.

    """
    a, _, _ = readers
    with pytest.raises(UserNotFoundError if unknown else SelfFollowError):
        user_dao.create_follow_request(a, UNKNOWN_ID if unknown else a)


def test_lists(
    user_dao: UserDAO, readers: tuple[int, int, int], cursor: RealDictCursor,
) -> None:
    """Resolve the other reader and order each direction by creation time.

    Parameters
    ----------
    user_dao : UserDAO
        Account DAO bound to the test transaction.
    readers : tuple[int, int, int]
        IDs of the three test readers.
    cursor : RealDictCursor
        Cursor shared by the current transaction.

    """
    a, b, c = readers
    for pair in [(a, b), (a, c), (c, b)]:
        user_dao.create_follow_request(*pair)
    cursor.execute(
        "UPDATE follow_requests SET created_at = %s "
        "WHERE requester_id = %s AND target_id = %s",
        ("2000-01-01", a, b),
    )
    for rows, ids in [
        (user_dao.list_incoming_follow_requests(b), [c, a]),
        (user_dao.list_outgoing_follow_requests(a), [c, b]),
    ]:
        assert [user.id_user for user, _ in rows] == ids
        for user, created_at in rows:
            assert user == user_dao.read(user.id_user)
            assert isinstance(created_at, datetime)


@pytest.mark.parametrize("existing", [False, True])
def test_accept(
    user_dao: UserDAO, readers: tuple[int, int, int], *, existing: bool,
) -> None:
    """Accepting consumes the request even if the follow already exists.

    Parameters
    ----------
    user_dao : UserDAO
        Account DAO bound to the test transaction.
    readers : tuple[int, int, int]
        IDs of the three test readers.
    existing : bool
        Whether the requester already follows the recipient.

    """
    a, b, _ = readers
    if existing:
        user_dao.add_follow(a, b)
    user_dao.create_follow_request(a, b)
    user_dao.accept_follow_request(a, b)
    assert user_dao.is_following(a, b)
    assert not user_dao.follow_request_exists(a, b)
    with pytest.raises(FollowRequestNotFoundError):
        user_dao.accept_follow_request(a, b)


def test_delete(user_dao: UserDAO, readers: tuple[int, int, int]) -> None:
    """Deleting twice reports the missing request.

    Parameters
    ----------
    user_dao : UserDAO
        Account DAO bound to the test transaction.
    readers : tuple[int, int, int]
        IDs of the three test readers.

    """
    a, b, _ = readers
    user_dao.create_follow_request(a, b)
    user_dao.delete_follow_request(a, b)
    assert not user_dao.follow_request_exists(a, b)
    with pytest.raises(FollowRequestNotFoundError):
        user_dao.delete_follow_request(a, b)


def test_accept_all(user_dao: UserDAO, readers: tuple[int, int, int]) -> None:
    """Count all moved requests and leave other targets untouched.

    Parameters
    ----------
    user_dao : UserDAO
        Account DAO bound to the test transaction.
    readers : tuple[int, int, int]
        IDs of the three test readers.

    """
    a, b, c = readers
    for pair in [(a, b), (c, b), (a, c)]:
        user_dao.create_follow_request(*pair)
    user_dao.add_follow(a, b)
    assert user_dao.accept_all_follow_requests(b) == REQUEST_COUNT
    assert user_dao.list_incoming_follow_requests(b) == []
    assert user_dao.follow_request_exists(a, c)
    assert user_dao.get_following_ids(a) == {b}
    assert user_dao.get_following_ids(c) == {b}


def test_cascade(
    user_dao: UserDAO, readers: tuple[int, int, int], cursor: RealDictCursor,
) -> None:
    """Deleting an account removes requests in both directions.

    Parameters
    ----------
    user_dao : UserDAO
        Account DAO bound to the test transaction.
    readers : tuple[int, int, int]
        IDs of the three test readers.
    cursor : RealDictCursor
        Cursor shared by the current transaction.

    """
    a, b, c = readers
    user_dao.create_follow_request(a, b)
    user_dao.create_follow_request(b, c)
    cursor.execute("DELETE FROM users WHERE id_user = %s", (b,))
    assert user_dao.list_outgoing_follow_requests(a) == []
    assert user_dao.list_incoming_follow_requests(c) == []
