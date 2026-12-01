"""Unit tests for UserService.

The UserDAO is replaced by a mock: no database is needed.
"""

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from unittest.mock import Mock

import jwt
import pytest
from pydantic import ValidationError
from pytest_mock import MockerFixture

from src.core.config import settings
from src.core.security import ALGORITHM, verify_password
from src.dao.users_dao import UserDAO
from src.models import Token, User, UserCreate, UserRegister
from src.models.users import UserSettingsUpdate, UserUpdatePassword
from src.services.users_service import UserService
from src.utils.exceptions import (
    AlreadyFollowingError,
    AuthError,
    EmailAlreadyExistsError,
    FollowRequestAlreadyExistsError,
    FollowRequestNotFoundError,
    NotFollowingError,
    PrivateProfileError,
    SelfFollowError,
    SelfUnfollowError,
    UserAlreadyExistsError,
    UserNotFoundError,
)

if TYPE_CHECKING:
    from collections.abc import Callable


USERNAME = "johndoe"
EMAIL = "john@ensai.fr"
PASSWORD = "readingpass123"
FAKE_JWT = "fake.jwt.value"


@pytest.fixture
def mock_dao(mocker: MockerFixture) -> Mock:
    """Return a fake UserDAO with the same methods as the real one."""
    dao = mocker.Mock(spec=UserDAO)
    dao.is_following.return_value = False
    return dao


@pytest.fixture
def service(mock_dao: Mock) -> UserService:
    """Return a UserService using the mocked DAO."""
    return UserService(mock_dao)


@pytest.fixture
def db_user() -> User:
    """Return a user as stored in the database."""
    return User(
        id_user=1,
        username=USERNAME,
        email=EMAIL,
        password_hash="hashedpwd",
    )


class TestAuthenticate:
    """Tests for UserService.authenticate (used by UserService.login)."""

    def test_valid(
        self,
        service: UserService,
        mock_dao: Mock,
        db_user: User,
        mocker: MockerFixture,
    ) -> None:
        """Right username and password: the user is returned."""
        mock_dao.read_by_username.return_value = db_user
        mocker.patch(
            "src.services.users_service.verify_password",
            return_value=True,
        )

        user = service.authenticate(USERNAME, PASSWORD)

        assert user == db_user
        mock_dao.read_by_username.assert_called_once_with(USERNAME)

    def test_user_not_found(
        self,
        service: UserService,
        mock_dao: Mock,
    ) -> None:
        """Unknown username: UserNotFoundError."""
        mock_dao.read_by_username.return_value = None

        with pytest.raises(UserNotFoundError):
            service.authenticate(USERNAME, PASSWORD)

        mock_dao.read_by_username.assert_called_once_with(USERNAME)

    def test_wrong_password(
        self,
        service: UserService,
        mock_dao: Mock,
        db_user: User,
        mocker: MockerFixture,
    ) -> None:
        """Wrong password: AuthError."""
        mock_dao.read_by_username.return_value = db_user
        mocker.patch(
            "src.services.users_service.verify_password",
            return_value=False,
        )

        with pytest.raises(AuthError):
            service.authenticate(USERNAME, "wrongpass")


class TestLogin:
    """Tests for UserService.login (POST /auth/login)."""

    def test_valid(
        self,
        service: UserService,
        mock_dao: Mock,
        db_user: User,
        mocker: MockerFixture,
    ) -> None:
        """Right credentials: a signed JWT for this user is returned."""
        mock_dao.read_by_username.return_value = db_user
        mocker.patch(
            "src.services.users_service.verify_password",
            return_value=True,
        )

        token = service.login(USERNAME, PASSWORD)

        assert isinstance(token, Token)
        assert token.token_type == settings.TOKEN_TYPE
        payload = jwt.decode(
            token.access_token,
            settings.SECRET_KEY,
            algorithms=[ALGORITHM],
        )
        assert payload["sub"] == str(db_user.id_user)
        assert "exp" in payload

    def test_token_lifetime(
        self,
        service: UserService,
        mock_dao: Mock,
        db_user: User,
        mocker: MockerFixture,
    ) -> None:
        """The token is built for the user id with the configured lifetime."""
        mock_dao.read_by_username.return_value = db_user
        mocker.patch(
            "src.services.users_service.verify_password",
            return_value=True,
        )
        mock_create = mocker.patch(
            "src.services.users_service.create_access_token",
            return_value=FAKE_JWT,
        )

        token = service.login(USERNAME, PASSWORD)

        assert token.access_token == FAKE_JWT
        mock_create.assert_called_once_with(
            db_user.id_user,
            expires_delta=timedelta(
                minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
            ),
        )

    def test_user_not_found(
        self,
        service: UserService,
        mock_dao: Mock,
        mocker: MockerFixture,
    ) -> None:
        """Unknown username: UserNotFoundError, no token created."""
        mock_dao.read_by_username.return_value = None
        mock_create = mocker.patch(
            "src.services.users_service.create_access_token",
        )

        with pytest.raises(UserNotFoundError):
            service.login(USERNAME, PASSWORD)

        mock_create.assert_not_called()

    def test_wrong_password(
        self,
        service: UserService,
        mock_dao: Mock,
        db_user: User,
        mocker: MockerFixture,
    ) -> None:
        """Wrong password: AuthError, no token created."""
        mock_dao.read_by_username.return_value = db_user
        mocker.patch(
            "src.services.users_service.verify_password",
            return_value=False,
        )
        mock_create = mocker.patch(
            "src.services.users_service.create_access_token",
        )

        with pytest.raises(AuthError):
            service.login(USERNAME, "wrongpass")

        mock_create.assert_not_called()


class TestRegister:
    """Tests for UserService.register (POST /auth/register)."""

    @pytest.fixture
    def user_in(self) -> UserRegister:
        """Return the registration data sent by the client."""
        return UserRegister(username=USERNAME, email=EMAIL, password=PASSWORD)

    def test_valid(
        self,
        service: UserService,
        mock_dao: Mock,
        user_in: UserRegister,
        db_user: User,
    ) -> None:
        """New username and email: the user is created and returned."""
        mock_dao.read_by_username.return_value = None
        mock_dao.read_by_email.return_value = None
        mock_dao.create.return_value = db_user

        user = service.register(user_in)

        assert user == db_user
        mock_dao.read_by_username.assert_called_once_with(USERNAME)
        mock_dao.read_by_email.assert_called_once_with(EMAIL)
        mock_dao.create.assert_called_once()

    def test_password_is_hashed(
        self,
        service: UserService,
        mock_dao: Mock,
        user_in: UserRegister,
    ) -> None:
        """The DAO receives a bcrypt hash, never the plain password."""
        mock_dao.read_by_username.return_value = None
        mock_dao.read_by_email.return_value = None

        service.register(user_in)

        user_create: UserCreate = mock_dao.create.call_args[0][0]
        assert user_create.username == USERNAME
        assert user_create.email == EMAIL
        assert "password" not in user_create.model_dump()
        assert user_create.password_hash != PASSWORD
        assert verify_password(PASSWORD, user_create.password_hash)

    def test_username_taken(
        self,
        service: UserService,
        mock_dao: Mock,
        user_in: UserRegister,
        db_user: User,
    ) -> None:
        """Username already used: UserAlreadyExistsError, nothing created."""
        mock_dao.read_by_username.return_value = db_user

        with pytest.raises(UserAlreadyExistsError):
            service.register(user_in)

        mock_dao.create.assert_not_called()

    def test_email_taken(
        self,
        service: UserService,
        mock_dao: Mock,
        user_in: UserRegister,
        db_user: User,
    ) -> None:
        """Email already used: EmailAlreadyExistsError, nothing created."""
        mock_dao.read_by_username.return_value = None
        mock_dao.read_by_email.return_value = db_user

        with pytest.raises(EmailAlreadyExistsError):
            service.register(user_in)

        mock_dao.create.assert_not_called()


class TestSearchUsers:
    """Tests for UserService.search_users."""

    def test_search_valid(
        self,
        service: UserService,
        mock_dao: Mock,
        db_user: User,
    ) -> None:
        """Searching with a valid query returns matching users."""
        mock_dao.search_by_username.return_value = [db_user]

        result = service.search_users("john")

        assert result == [db_user]
        mock_dao.search_by_username.assert_called_once_with("john", limit=10)

    def test_search_whitespace_trimmed(
        self,
        service: UserService,
        mock_dao: Mock,
        db_user: User,
    ) -> None:
        """Leading/trailing spaces are trimmed before querying the DAO."""
        mock_dao.search_by_username.return_value = [db_user]

        result = service.search_users("  john  ", limit=5)

        assert result == [db_user]
        mock_dao.search_by_username.assert_called_once_with("john", limit=5)

    def test_search_empty_query(
        self,
        service: UserService,
        mock_dao: Mock,
    ) -> None:
        """Empty query returns an empty list without calling the DAO."""
        result = service.search_users("   ")

        assert result == []
        mock_dao.search_by_username.assert_not_called()


class TestFollowUser:
    """Tests for UserService.follow_user."""

    def test_follow_valid(
        self,
        service: UserService,
        mock_dao: Mock,
        db_user: User,
    ) -> None:
        """Following another existing user succeeds."""
        mock_dao.read.return_value = db_user

        assert service.follow_user(1, 2) == "following"
        mock_dao.create_follow_request.assert_not_called()

        mock_dao.read.assert_called_once_with(2, for_follow=True)
        mock_dao.add_follow.assert_called_once_with(1, 2)

    def test_follow_self_rejected(
        self,
        service: UserService,
        mock_dao: Mock,
    ) -> None:
        """Following oneself raises SelfFollowError."""
        with pytest.raises(SelfFollowError):
            service.follow_user(follower_id=1, following_id=1)

        mock_dao.read.assert_not_called()
        mock_dao.add_follow.assert_not_called()

    def test_follow_target_not_found(
        self,
        service: UserService,
        mock_dao: Mock,
    ) -> None:
        """Following a nonexistent user raises UserNotFoundError."""
        mock_dao.read.return_value = None

        with pytest.raises(UserNotFoundError):
            service.follow_user(follower_id=1, following_id=999)

        mock_dao.read.assert_called_once_with(999, for_follow=True)
        mock_dao.add_follow.assert_not_called()

    def test_follow_already_following(
        self,
        service: UserService,
        mock_dao: Mock,
        db_user: User,
    ) -> None:
        """Following an already followed user raises AlreadyFollowingError."""
        mock_dao.read.return_value = db_user
        mock_dao.add_follow.side_effect = AlreadyFollowingError

        with pytest.raises(AlreadyFollowingError):
            service.follow_user(follower_id=1, following_id=2)

        mock_dao.add_follow.assert_called_once_with(1, 2)


class TestUnfollowUser:
    """Tests for UserService.unfollow_user."""

    def test_unfollow_valid(
        self,
        service: UserService,
        mock_dao: Mock,
        db_user: User,
    ) -> None:
        """Unfollowing an existing followed user succeeds."""
        mock_dao.read.return_value = db_user

        service.unfollow_user(follower_id=1, following_id=2)

        mock_dao.read.assert_called_once_with(2)
        mock_dao.remove_follow.assert_called_once_with(1, 2)

    def test_unfollow_self_rejected(
        self,
        service: UserService,
        mock_dao: Mock,
    ) -> None:
        """Unfollowing oneself raises SelfUnfollowError."""
        with pytest.raises(SelfUnfollowError):
            service.unfollow_user(follower_id=1, following_id=1)

        mock_dao.read.assert_not_called()
        mock_dao.remove_follow.assert_not_called()

    def test_unfollow_target_not_found(
        self,
        service: UserService,
        mock_dao: Mock,
    ) -> None:
        """Unfollowing a nonexistent user raises UserNotFoundError."""
        mock_dao.read.return_value = None

        with pytest.raises(UserNotFoundError):
            service.unfollow_user(follower_id=1, following_id=999)

        mock_dao.read.assert_called_once_with(999)
        mock_dao.remove_follow.assert_not_called()

    def test_unfollow_not_following(
        self,
        service: UserService,
        mock_dao: Mock,
        db_user: User,
    ) -> None:
        """Unfollowing when not following raises NotFollowingError."""
        mock_dao.read.return_value = db_user
        mock_dao.remove_follow.side_effect = NotFollowingError

        with pytest.raises(NotFollowingError):
            service.unfollow_user(follower_id=1, following_id=2)

        mock_dao.remove_follow.assert_called_once_with(1, 2)


class TestGetFollowers:
    """Tests for UserService.get_followers."""

    def test_get_followers_valid(
        self,
        service: UserService,
        mock_dao: Mock,
        db_user: User,
    ) -> None:
        """Retrieving followers for an existing user returns follower list."""
        follower = User(
            id_user=2,
            username="bob",
            email="bob@ensai.fr",
            password_hash="hash",
            bio="bio",
            profile_picture="pic",
        )
        mock_dao.read.return_value = db_user
        mock_dao.get_followers.return_value = [follower]

        result = service.get_followers(1)

        assert result == [follower]
        mock_dao.read.assert_called_once_with(1)
        mock_dao.get_followers.assert_called_once_with(1)

    def test_get_followers_empty(
        self,
        service: UserService,
        mock_dao: Mock,
        db_user: User,
    ) -> None:
        """User with no followers returns an empty list."""
        mock_dao.read.return_value = db_user
        mock_dao.get_followers.return_value = []

        result = service.get_followers(1)

        assert result == []
        mock_dao.read.assert_called_once_with(1)
        mock_dao.get_followers.assert_called_once_with(1)

    def test_get_followers_user_not_found(
        self,
        service: UserService,
        mock_dao: Mock,
    ) -> None:
        """Followers for nonexistent user raises UserNotFoundError."""
        mock_dao.read.return_value = None

        with pytest.raises(UserNotFoundError):
            service.get_followers(999)

        mock_dao.read.assert_called_once_with(999)
        mock_dao.get_followers.assert_not_called()


class TestGetFollowing:
    """Tests for UserService.get_following."""

    def test_get_following_valid(
        self,
        service: UserService,
        mock_dao: Mock,
        db_user: User,
    ) -> None:
        """Retrieving followed users returns following list."""
        followed = User(
            id_user=2,
            username="bob",
            email="bob@ensai.fr",
            password_hash="hash",
            bio="bio",
            profile_picture="pic",
        )
        mock_dao.read.return_value = db_user
        mock_dao.get_following.return_value = [followed]

        result = service.get_following(1)

        assert result == [followed]
        mock_dao.read.assert_called_once_with(1)
        mock_dao.get_following.assert_called_once_with(1)

    def test_get_following_empty(
        self,
        service: UserService,
        mock_dao: Mock,
        db_user: User,
    ) -> None:
        """User following nobody returns an empty list."""
        mock_dao.read.return_value = db_user
        mock_dao.get_following.return_value = []

        result = service.get_following(1)

        assert result == []
        mock_dao.read.assert_called_once_with(1)
        mock_dao.get_following.assert_called_once_with(1)

    def test_get_following_user_not_found(
        self,
        service: UserService,
        mock_dao: Mock,
    ) -> None:
        """Followed users for nonexistent user raises UserNotFoundError."""
        mock_dao.read.return_value = None

        with pytest.raises(UserNotFoundError):
            service.get_following(999)

        mock_dao.read.assert_called_once_with(999)
        mock_dao.get_following.assert_not_called()


class TestEnsureProfileVisible:
    """Tests for UserService.ensure_profile_visible."""

    def test_public_profile_visible_to_anyone(
        self,
        service: UserService,
        db_user: User,
    ) -> None:
        """A public profile can be seen by another user."""
        service.ensure_profile_visible(db_user, viewer_id=2)

    def test_private_profile_visible_to_owner(
        self,
        service: UserService,
        db_user: User,
    ) -> None:
        """The owner of a private profile can still see it."""
        db_user.profile_visibility = "private"

        service.ensure_profile_visible(db_user, viewer_id=1)

    def test_private_profile_hidden_from_others(
        self,
        service: UserService,
        db_user: User,
    ) -> None:
        """Another user gets PrivateProfileError on a private profile."""
        db_user.profile_visibility = "private"

        with pytest.raises(PrivateProfileError):
            service.ensure_profile_visible(db_user, viewer_id=2)


class TestPasswordLength:
    """bcrypt ignores what comes after 72 bytes, so longer is refused."""

    def test_72_bytes_accepted(self) -> None:
        """36 two-byte letters make exactly 72 bytes: accepted."""
        user = UserRegister(username=USERNAME, email=EMAIL, password="é" * 36)

        assert user.password == "é" * 36

    def test_more_than_72_bytes_refused(self) -> None:
        """A password under 72 characters but over 72 bytes is refused."""
        with pytest.raises(ValidationError, match="72 bytes"):
            UserRegister(username=USERNAME, email=EMAIL, password="é" * 37)

    def test_new_password_more_than_72_bytes_refused(self) -> None:
        """The same limit applies when changing the password."""
        with pytest.raises(ValidationError, match="72 bytes"):
            UserUpdatePassword(
                current_password=PASSWORD,
                new_password="é" * 37,
            )


def test_private_follow(
    service: UserService, mock_dao: Mock, db_user: User,
) -> None:
    """Distinguish a new request from pending and approved relationships.

    Parameters
    ----------
    service : UserService
        Account service backed by the mock DAO.
    mock_dao : Mock
        Mock account persistence layer.
    db_user : User
        Reader returned by the mock DAO.

    """
    db_user.profile_visibility = "private"
    mock_dao.read.return_value = db_user
    mock_dao.follow_request_exists.return_value = False
    assert service.follow_user(2, 1) == "requested"
    mock_dao.create_follow_request.assert_called_once_with(2, 1)
    mock_dao.follow_request_exists.return_value = True
    with pytest.raises(FollowRequestAlreadyExistsError):
        service.follow_user(2, 1)
    mock_dao.is_following.return_value = True
    with pytest.raises(AlreadyFollowingError):
        service.follow_user(2, 1)
    mock_dao.create_follow_request.assert_called_once()
    mock_dao.add_follow.assert_not_called()


@pytest.mark.parametrize("operation", ["accept", "decline", "cancel"])
def test_resolve_request(
    service: UserService, mock_dao: Mock, operation: str,
) -> None:
    """Scope request mutations to the correct requester and target.

    Parameters
    ----------
    service : UserService
        Account service backed by the mock DAO.
    mock_dao : Mock
        Mock account persistence layer.
    operation : str
        Request mutation under test.

    """
    resolve: Callable[[int, int], None]
    if operation == "cancel":
        resolve = service.cancel_follow_request
        pair = (1, 2)
    else:
        resolve = (
            service.accept_follow_request
            if operation == "accept"
            else service.decline_follow_request
        )
        pair = (2, 1)
    change = (
        mock_dao.accept_follow_request
        if operation == "accept"
        else mock_dao.delete_follow_request
    )
    resolve(*pair)
    change.assert_called_once_with(1, 2)
    change.side_effect = FollowRequestNotFoundError
    with pytest.raises(FollowRequestNotFoundError):
        resolve(*pair)


def test_missing_target(service: UserService, mock_dao: Mock) -> None:
    """Cancel and remove require the other reader to exist.

    Parameters
    ----------
    service : UserService
        Account service backed by the mock DAO.
    mock_dao : Mock
        Mock account persistence layer.

    """
    mock_dao.read.return_value = None
    with pytest.raises(UserNotFoundError):
        service.cancel_follow_request(1, 2)
    with pytest.raises(UserNotFoundError):
        service.remove_follower(1, 2)


def test_remove_follower(service: UserService, mock_dao: Mock) -> None:
    """Remove only the incoming relationship.

    Parameters
    ----------
    service : UserService
        Account service backed by the mock DAO.
    mock_dao : Mock
        Mock account persistence layer.

    """
    with pytest.raises(SelfUnfollowError):
        service.remove_follower(1, 1)
    service.remove_follower(1, 2)
    mock_dao.remove_follow.assert_called_once_with(2, 1)
    mock_dao.remove_follow.side_effect = NotFollowingError
    with pytest.raises(NotFollowingError):
        service.remove_follower(1, 2)


def test_request_profiles(
    service: UserService, mock_dao: Mock, db_user: User,
) -> None:
    """Expose public fields and the request timestamp in both lists.

    Parameters
    ----------
    service : UserService
        Account service backed by the mock DAO.
    mock_dao : Mock
        Mock account persistence layer.
    db_user : User
        Reader returned by the mock DAO.

    """
    now = datetime.now(UTC)
    for read, query in [
        (service.list_follow_requests, mock_dao.list_incoming_follow_requests),
        (
            service.list_sent_follow_requests,
            mock_dao.list_outgoing_follow_requests,
        ),
    ]:
        query.return_value = [(db_user, now)]
        (item,) = read(2)
        assert item.created_at == now
        assert item.user.username == db_user.username
        assert {"password_hash", "email"}.isdisjoint(item.user.model_dump())
        query.assert_called_once_with(2)


def test_visibility(
    service: UserService, mock_dao: Mock, db_user: User,
) -> None:
    """Only private third-party profiles require a follow lookup.

    Parameters
    ----------
    service : UserService
        Account service backed by the mock DAO.
    mock_dao : Mock
        Mock account persistence layer.
    db_user : User
        Reader returned by the mock DAO.

    """
    assert service.can_view_profile(db_user, 2)
    db_user.profile_visibility = "private"
    assert service.can_view_profile(db_user, db_user.id_user)
    mock_dao.is_following.assert_not_called()
    assert not service.can_view_profile(db_user, 2)
    mock_dao.is_following.return_value = True
    service.ensure_profile_visible(db_user, 2)
    mock_dao.get_following_ids.return_value = {db_user.id_user}
    stranger = db_user.model_copy(update={"id_user": 3})
    assert service.visible_ids([db_user, stranger], 2) == [db_user.id_user]
    mock_dao.get_following_ids.assert_called_once_with(2)


@pytest.mark.parametrize(
    "expected", ["self", "none", "following", "requested"],
)
def test_relationship(
    service: UserService, mock_dao: Mock, db_user: User, expected: str,
) -> None:
    """Describe each relationship and its effect on private access.

    Parameters
    ----------
    service : UserService
        Account service backed by the mock DAO.
    mock_dao : Mock
        Mock account persistence layer.
    db_user : User
        Reader returned by the mock DAO.
    expected : str
        Expected relationship status.

    """
    db_user.profile_visibility = "private"
    mock_dao.read.return_value = db_user
    mock_dao.is_following.side_effect = [expected == "following", True]
    mock_dao.follow_request_exists.return_value = expected == "requested"
    result = service.get_relationship(1 if expected == "self" else 2, 1)
    assert result.status == expected
    assert result.can_view == (expected in {"self", "following"})
    assert result.follows_you == (expected != "self")


@pytest.mark.parametrize(
    "settings_in",
    [
        UserSettingsUpdate(profile_visibility="public"),
        UserSettingsUpdate(profile_visibility="private"),
        UserSettingsUpdate(theme="night"),
    ],
)
def test_auto_accept(
    service: UserService, mock_dao: Mock, settings_in: UserSettingsUpdate,
) -> None:
    """Only an explicit switch to public accepts outstanding requests.

    Parameters
    ----------
    service : UserService
        Account service backed by the mock DAO.
    mock_dao : Mock
        Mock account persistence layer.
    settings_in : UserSettingsUpdate
        Settings submitted by the reader.

    """
    service.update_settings(1, settings_in)
    if settings_in.profile_visibility == "public":
        mock_dao.accept_all_follow_requests.assert_called_once_with(1)
    else:
        mock_dao.accept_all_follow_requests.assert_not_called()
