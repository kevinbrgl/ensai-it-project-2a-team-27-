"""Service layer for user operations.

This module provides business logic for user-related operations.
Exceptions are raised for not found, duplicates, authentication,
social actions, password errors, or blocked accounts.
"""

from datetime import UTC, datetime, timedelta
from typing import Literal

from src.core.config import settings
from src.core.security import (
    create_access_token,
    get_password_hash,
    verify_password,
)
from src.dao.users_dao import UserDAO
from src.models.misc import Token
from src.models.users import (
    FollowRequestRead,
    FollowStatus,
    RelationshipRead,
    User,
    UserCreate,
    UserPublic,
    UserRegister,
    UserSettingsUpdate,
    UserUpdate,
    UserUpdateFull,
    UserUpdatePassword,
)
from src.utils.exceptions import (
    AccountBannedError,
    AccountSuspendedError,
    AlreadyFollowingError,
    AuthError,
    EmailAlreadyExistsError,
    FollowRequestAlreadyExistsError,
    IncorrectPasswordError,
    PrivateProfileError,
    SamePasswordError,
    SelfFollowError,
    SelfUnfollowError,
    UserAlreadyExistsError,
    UserNotFoundError,
)


class UserService:  # ruff: ignore[too-many-public-methods]
    """Manage accounts, authentication, and follow relationships.

    Attributes
    ----------
    dao : UserDAO
        Associated UserDAO object.

    """

    def __init__(self, user_dao: UserDAO) -> None:
        """Initialize UserService with a UserDAO.

        Parameters
        ----------
        user_dao : UserDAO
            DAO used to access users.

        """
        self.dao = user_dao

    def authenticate(self, username: str, password: str) -> User:
        """Authenticate a user by username and password.

        Parameters
        ----------
        username : str
            Username of the user.
        password : str
            Password of the user.

        Returns
        -------
        User
            The authenticated User object.

        Raises
        ------
        UserNotFoundError
            If the username does not exist.
        AuthError
            If the password is incorrect.

        """
        db_user = self.dao.read_by_username(username)
        if db_user is None:
            raise UserNotFoundError(username=username)
        if not verify_password(password, db_user.password_hash):
            raise AuthError
        return db_user

    def login(self, username: str, password: str) -> Token:
        """Authenticate a user and create an access token.

        Parameters
        ----------
        username : str
            Username of the user.
        password : str
            Plain password of the user.

        Returns
        -------
        Token
            Token containing the JWT and its type.

        Notes
        -----
        An unknown username raises ``UserNotFoundError`` and an incorrect
        password raises ``AuthError``. A banned account raises
        ``AccountBannedError``. A suspended account raises
        ``AccountSuspendedError``.

        """
        user = self.authenticate(username, password)
        self.ensure_active(user)
        access_token = create_access_token(
            user.id_user,
            expires_delta=timedelta(
                minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
            ),
        )
        return Token(
            access_token=access_token,
            token_type=settings.TOKEN_TYPE,
        )

    def register(self, user_in: UserRegister) -> User:
        """Register a new user.

        Parameters
        ----------
        user_in : UserRegister
            User registration data.

        Returns
        -------
        User
            The created User object.

        Raises
        ------
        UserAlreadyExistsError
            If the username is taken.
        EmailAlreadyExistsError
            If the email is taken.

        """
        if self.dao.read_by_username(user_in.username) is not None:
            raise UserAlreadyExistsError(user_in.username)
        if self.dao.read_by_email(user_in.email) is not None:
            raise EmailAlreadyExistsError(user_in.email)

        user_create = UserCreate(
            username=user_in.username,
            email=user_in.email,
            password_hash=get_password_hash(user_in.password),
        )
        return self.dao.create(user_create)

    def read(self, user_id: int) -> User:
        """Read a user by their ID.

        Parameters
        ----------
        user_id : int
            ID of the user to read.

        Returns
        -------
        User
            The User object.

        Raises
        ------
        UserNotFoundError
            If user is not found.

        """
        user = self.dao.read(user_id)
        if user is None:
            raise UserNotFoundError(user_id=user_id)
        return user

    def read_by_username(self, username: str) -> User:
        """Read a user by their username.

        Parameters
        ----------
        username : str
            Username of the user to read.

        Returns
        -------
        User
            The User object.

        Raises
        ------
        UserNotFoundError
            If user is not found.

        """
        user = self.dao.read_by_username(username)
        if user is None:
            raise UserNotFoundError(username=username)
        return user

    def search_users(self, username: str, limit: int = 10) -> list[User]:
        """Search users whose username matches the query.

        Parameters
        ----------
        username : str
            Query string to match.
        limit : int, optional
            Maximum number of users to return.

        Returns
        -------
        list[User]
            Matching users, or an empty list for a blank query or no matches.

        """
        query = username.strip()
        if not query:
            return []
        return self.dao.search_by_username(query, limit=limit)

    def follow_user(
        self,
        follower_id: int,
        following_id: int,
    ) -> Literal["following", "requested"]:
        """Follow another user.

        Parameters
        ----------
        follower_id : int
            ID of the follower.
        following_id : int
            ID of the user being followed.

        Returns
        -------
        Literal["following", "requested"]
            Immediate follow for a public target or a pending request.

        Raises
        ------
        SelfFollowError
            If a user attempts to follow themselves.
        UserNotFoundError
            If the target user does not exist.
        AlreadyFollowingError
            If the requester already follows the target.
        FollowRequestAlreadyExistsError
            If this private reader already has a request from the requester.

        """
        if follower_id == following_id:
            raise SelfFollowError
        target = self.dao.read(following_id, for_follow=True)
        if target is None:
            raise UserNotFoundError(user_id=following_id)
        if self.dao.is_following(follower_id, following_id):
            raise AlreadyFollowingError
        if target.profile_visibility == "private":
            if self.dao.follow_request_exists(follower_id, following_id):
                raise FollowRequestAlreadyExistsError
            self.dao.create_follow_request(follower_id, following_id)
            return "requested"
        self.dao.add_follow(follower_id, following_id)
        return "following"

    def unfollow_user(self, follower_id: int, following_id: int) -> None:
        """Unfollow another user.

        Parameters
        ----------
        follower_id : int
            ID of the follower.
        following_id : int
            ID of the user being unfollowed.

        Raises
        ------
        SelfUnfollowError
            If a user attempts to unfollow themselves.
        UserNotFoundError
            If the target user does not exist.

        Notes
        -----
        A missing follow relationship raises ``NotFollowingError``.

        """
        if follower_id == following_id:
            raise SelfUnfollowError
        if self.dao.read(following_id) is None:
            raise UserNotFoundError(user_id=following_id)
        self.dao.remove_follow(follower_id, following_id)

    def get_followers(self, user_id: int) -> list[User]:
        """Get the followers of a user.

        Parameters
        ----------
        user_id : int
            ID of the user whose followers to retrieve.

        Returns
        -------
        list[User]
            List of User objects who follow the user.

        Raises
        ------
        UserNotFoundError
            If the user does not exist.

        """
        if self.dao.read(user_id) is None:
            raise UserNotFoundError(user_id=user_id)
        return self.dao.get_followers(user_id)

    def get_following(self, user_id: int) -> list[User]:
        """Get the users followed by a user.

        Parameters
        ----------
        user_id : int
            ID of the user whose followed users to retrieve.

        Returns
        -------
        list[User]
            List of User objects followed by the user.

        Raises
        ------
        UserNotFoundError
            If the user does not exist.

        """
        if self.dao.read(user_id) is None:
            raise UserNotFoundError(user_id=user_id)
        return self.dao.get_following(user_id)

    def update_password(
        self,
        current_user: User,
        body: UserUpdatePassword,
    ) -> User:
        """Update a user's password.

        Parameters
        ----------
        current_user : User
            The logged-in user.
        body : UserUpdatePassword
            Password update data.

        Returns
        -------
        User
            The updated User object.

        Raises
        ------
        IncorrectPasswordError
            If current password is incorrect.
        SamePasswordError
            If new password is the same as old.
        UserNotFoundError
            If user is not found after update.

        """
        if not verify_password(
            body.current_password,
            current_user.password_hash,
        ):
            raise IncorrectPasswordError
        if body.current_password == body.new_password:
            raise SamePasswordError

        user = self.dao.update(
            current_user.id_user,
            UserUpdateFull(
                password_hash=get_password_hash(body.new_password),
            ),
        )
        if user is None:
            raise UserNotFoundError(user_id=current_user.id_user)
        return user

    def update(self, user_id: int, user_in: UserUpdate) -> User:
        """Update a user's information.

        Parameters
        ----------
        user_id : int
            ID of the user to update.
        user_in : UserUpdate
            User update data.

        Returns
        -------
        User
            The updated User object.

        Raises
        ------
        UserNotFoundError
            If user is not found after update.

        Notes
        -----
        An empty update raises ``ValueError``. A duplicate username raises
        ``UserAlreadyExistsError`` and a duplicate email address raises
        ``EmailAlreadyExistsError``.

        """
        user = self.dao.update(
            user_id,
            UserUpdateFull(**user_in.model_dump(exclude_unset=True)),
        )
        if user is None:
            raise UserNotFoundError(user_id=user_id)
        return user

    @staticmethod
    def ensure_active(user: User) -> None:
        """Check whether an account can be used.

        Parameters
        ----------
        user : User
            The user to check.

        Raises
        ------
        AccountBannedError
            If the account is banned.
        AccountSuspendedError
            If the suspension is still running.

        """
        if user.is_banned:
            raise AccountBannedError
        if (
            user.suspended_until is not None
            and user.suspended_until > datetime.now(UTC)
        ):
            raise AccountSuspendedError(user.suspended_until)

    def can_view_profile(self, user: User, viewer_id: int) -> bool:
        """Return whether the viewer can see this reader's activity.

        Parameters
        ----------
        user : User
            Reader whose activity is requested.
        viewer_id : int
            Authenticated reader making the request.

        """
        return (
            user.profile_visibility == "public"
            or user.id_user == viewer_id
            or self.dao.is_following(viewer_id, user.id_user)
        )

    def ensure_profile_visible(self, user: User, viewer_id: int) -> None:
        """Check whether a viewer may see a user's library and activity.

        A private profile only shows its library, playlists, statistics and
        genre wheel to its owner and approved followers. Basic details stay
        visible, so the user can still be found and followed.

        Parameters
        ----------
        user : User
            The user whose profile is being viewed.
        viewer_id : int
            ID of the authenticated user viewing the profile.

        Raises
        ------
        PrivateProfileError
            If a private profile has not granted the viewer access.

        """
        if not self.can_view_profile(user, viewer_id):
            raise PrivateProfileError

    def update_settings(
        self,
        user_id: int,
        settings_in: UserSettingsUpdate,
    ) -> User:
        """Update a user's theme, profile visibility, or both.

        Parameters
        ----------
        user_id : int
            ID of the user.
        settings_in : UserSettingsUpdate
            New settings.

        Returns
        -------
        User
            The updated User object.

        Raises
        ------
        ValueError
            If no setting is given.
        UserNotFoundError
            If the user does not exist.

        """
        if (
            settings_in.theme is None
            and settings_in.profile_visibility is None
        ):
            msg = "Nothing to update."
            raise ValueError(msg)
        user = self.dao.update_settings(user_id, settings_in)
        if user is None:
            raise UserNotFoundError(user_id=user_id)
        if settings_in.profile_visibility == "public":
            self.dao.accept_all_follow_requests(user_id)
        return user

    def visible_ids(self, users: list[User], viewer_id: int) -> list[int]:
        """Get visible reader IDs using one query for the viewer's follows.

        Parameters
        ----------
        users : list[User]
            Reader profiles to check for visibility.
        viewer_id : int
            ID of the authenticated reader.

        Returns
        -------
        list[int]
            IDs of readers whose activity the viewer can access.

        """
        following = self.dao.get_following_ids(viewer_id)
        return [
            user.id_user
            for user in users
            if user.profile_visibility == "public"
            or user.id_user == viewer_id
            or user.id_user in following
        ]

    def cancel_follow_request(self, requester_id: int, target_id: int) -> None:
        """Withdraw a pending request to an existing reader.

        Parameters
        ----------
        requester_id : int
            ID of the reader asking to follow.
        target_id : int
            ID of the reader receiving the request.

        """
        self.read(target_id)
        self.dao.delete_follow_request(requester_id, target_id)

    def accept_follow_request(self, target_id: int, requester_id: int) -> None:
        """Approve a request addressed to the signed-in reader.

        Parameters
        ----------
        target_id : int
            ID of the reader receiving the request.
        requester_id : int
            ID of the reader asking to follow.

        """
        self.dao.accept_follow_request(requester_id, target_id)

    def decline_follow_request(
        self, target_id: int, requester_id: int,
    ) -> None:
        """Decline a request addressed to the signed-in reader.

        Parameters
        ----------
        target_id : int
            ID of the reader receiving the request.
        requester_id : int
            ID of the reader asking to follow.

        """
        self.dao.delete_follow_request(requester_id, target_id)

    def remove_follower(self, user_id: int, follower_id: int) -> None:
        """Revoke the specified reader's follow relationship.

        Parameters
        ----------
        user_id : int
            ID of the reader whose account is being queried.
        follower_id : int
            ID of the follower to remove.

        Raises
        ------
        SelfUnfollowError
            If both readers are the same person.

        """
        if user_id == follower_id:
            raise SelfUnfollowError
        self.read(follower_id)
        self.dao.remove_follow(follower_id, user_id)

    def list_follow_requests(self, user_id: int) -> list[FollowRequestRead]:
        """List the public profiles of readers waiting for approval.

        Parameters
        ----------
        user_id : int
            ID of the reader whose account is being queried.

        Returns
        -------
        list[FollowRequestRead]
            Public reader profiles and request timestamps, newest first.

        """
        return self._public_requests(
            self.dao.list_incoming_follow_requests(user_id),
        )

    def list_sent_follow_requests(
        self,
        user_id: int,
    ) -> list[FollowRequestRead]:
        """List outstanding requests sent by the signed-in reader.

        Parameters
        ----------
        user_id : int
            ID of the reader whose account is being queried.

        Returns
        -------
        list[FollowRequestRead]
            Public reader profiles and request timestamps, newest first.

        """
        return self._public_requests(
            self.dao.list_outgoing_follow_requests(user_id),
        )

    @staticmethod
    def _public_requests(
        rows: list[tuple[User, datetime]],
    ) -> list[FollowRequestRead]:
        return [
            FollowRequestRead(
                user=UserPublic.model_validate(user, from_attributes=True),
                created_at=created_at,
            )
            for user, created_at in rows
        ]

    def get_relationship(
        self, viewer_id: int, target_id: int,
    ) -> RelationshipRead:
        """Look up follow status in both directions and activity visibility.

        Parameters
        ----------
        viewer_id : int
            ID of the authenticated reader.
        target_id : int
            ID of the reader receiving the request.

        Returns
        -------
        RelationshipRead
            The outgoing status, reverse follow and visibility flags.

        """
        target = self.read(target_id)
        if viewer_id == target_id:
            return RelationshipRead(
                status="self", follows_you=False, can_view=True,
            )
        status: FollowStatus = "none"
        if self.dao.is_following(viewer_id, target_id):
            status = "following"
        elif self.dao.follow_request_exists(viewer_id, target_id):
            status = "requested"
        return RelationshipRead(
            status=status,
            follows_you=self.dao.is_following(target_id, viewer_id),
            can_view=target.profile_visibility == "public"
            or status == "following",
        )
