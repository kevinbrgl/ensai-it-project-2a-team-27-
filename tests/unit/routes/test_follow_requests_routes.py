"""HTTP contracts for follow requests, relationships and shared playlists."""

from collections.abc import Iterator
from datetime import UTC, datetime
from unittest.mock import Mock

import pytest
from fastapi import status
from fastapi.testclient import TestClient

from src.api.deps import (
    get_cursor,
    get_genre_wheel_service,
    get_library_service,
    get_playlist_service,
    get_stats_service,
    get_user,
    get_user_service,
)
from src.main import app
from src.models.genre_wheel import GenreWheel
from src.models.playlists import PlaylistDetails
from src.models.stats import UserStats
from src.models.users import (
    FollowRequestRead,
    RelationshipRead,
    User,
    UserPublic,
)
from src.services.genre_wheel_service import GenreWheelService
from src.services.library_service import LibraryService
from src.services.playlists_service import PlaylistService
from src.services.stats_service import StatsService
from src.services.users_service import UserService
from src.utils.exceptions import (
    DAOError,
    FollowRequestAlreadyExistsError,
    FollowRequestNotFoundError,
    NotFollowingError,
    PlaylistNotFoundError,
    PrivateProfileError,
    SelfUnfollowError,
    UserNotFoundError,
)

BASE = "/api/users"
INBOX = "/me/follow-requests"
DETAIL = "/2/playlists/5"
PUBLIC_FIELDS = {
    "id_user",
    "username",
    "profile_picture",
    "profile_visibility",
    "bio",
}
ENDPOINTS = [
    ("GET", "/me/follow-requests", "list_follow_requests"),
    ("GET", "/me/follow-requests/sent", "list_sent_follow_requests"),
    ("POST", "/me/follow-requests/2/accept", "accept_follow_request"),
    ("POST", "/me/follow-requests/2/decline", "decline_follow_request"),
    ("DELETE", "/me/followers/2", "remove_follower"),
    ("DELETE", "/2/follow-request", "cancel_follow_request"),
    ("GET", "/2/relationship", "get_relationship"),
    ("GET", DETAIL, "get_playlist"),
]


@pytest.fixture
def accounts() -> Mock:
    """Supply a mocked account service.

    Returns
    -------
    Mock
        A mock implementing the service interface.

    """
    return Mock(spec=UserService)


@pytest.fixture
def playlists() -> Mock:
    """Supply a mocked playlist service.

    Returns
    -------
    Mock
        A mock implementing the service interface.

    """
    return Mock(spec=PlaylistService)


@pytest.fixture
def client(accounts: Mock, playlists: Mock) -> Iterator[TestClient]:
    """Exercise the signed-in route without a database.

    Parameters
    ----------
    accounts : Mock
        Mock account service.
    playlists : Mock
        Mock playlist service.

    Yields
    ------
    TestClient
        Client with test dependencies installed.

    """
    viewer = User(
        id_user=1,
        username="alice",
        email="alice@ensai.fr",
        password_hash="hash",
    )
    app.dependency_overrides[get_user] = lambda: viewer
    app.dependency_overrides[get_user_service] = lambda: accounts
    app.dependency_overrides[get_playlist_service] = lambda: playlists
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_database_failure(
    client: TestClient,
    accounts: Mock,
    playlists: Mock,
    endpoint: tuple[str, str, str],
) -> None:
    """Translate a persistence failure at each new endpoint.

    Parameters
    ----------
    client : TestClient
        Test client for the application.
    accounts : Mock
        Mock account service.
    playlists : Mock
        Mock playlist service.
    endpoint : tuple[str, str, str]
        HTTP verb, path and corresponding service method.

    """
    verb, path, method = endpoint
    service = playlists if path == DETAIL else accounts
    getattr(service, method).side_effect = DAOError
    assert (
        client.request(verb, BASE + path).status_code
        == status.HTTP_500_INTERNAL_SERVER_ERROR
    )


@pytest.mark.parametrize(
    ("verb", "path"), [(verb, path) for verb, path, _ in ENDPOINTS],
)
def test_authentication(verb: str, path: str) -> None:
    """Require a bearer token before processing any social action.

    Parameters
    ----------
    verb : str
        HTTP method to exercise.
    path : str
        User-relative endpoint path.

    """
    app.dependency_overrides[get_cursor] = Mock
    try:
        assert (
            TestClient(app).request(verb, BASE + path).status_code
            == status.HTTP_401_UNAUTHORIZED
        )
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    ("path", "method"),
    [
        (INBOX, "list_follow_requests"),
        (INBOX + "/sent", "list_sent_follow_requests"),
    ],
)
def test_request_lists(
    client: TestClient, accounts: Mock, path: str, method: str,
) -> None:
    """Resolve literal me routes and serialize exactly the public fields.

    Parameters
    ----------
    client : TestClient
        Test client for the application.
    accounts : Mock
        Mock account service.
    path : str
        User-relative endpoint path.
    method : str
        Service method invoked by the route.

    """
    other = UserPublic(id_user=2, username="bob")
    getattr(accounts, method).return_value = [
        FollowRequestRead(user=other, created_at=datetime.now(UTC)),
    ]
    response = client.get(BASE + path)
    assert response.status_code == status.HTTP_200_OK
    (item,) = response.json()
    assert set(item["user"]) == PUBLIC_FIELDS
    assert item["created_at"]


@pytest.mark.parametrize(
    ("verb", "path", "method"),
    [item for item in ENDPOINTS if item[0] != "GET"],
)
def test_mutations(
    client: TestClient, accounts: Mock, verb: str, path: str, method: str,
) -> None:
    """Successful request mutations return an empty response.

    Parameters
    ----------
    client : TestClient
        Test client for the application.
    accounts : Mock
        Mock account service.
    verb : str
        HTTP method to exercise.
    path : str
        User-relative endpoint path.
    method : str
        Service method invoked by the route.

    """
    response = client.request(verb, BASE + path)
    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert not response.content
    getattr(accounts, method).assert_called_once_with(1, 2)


@pytest.mark.parametrize(
    "case",
    [
        (
            "POST",
            "/me/follow-requests/2/accept",
            "accept_follow_request",
            FollowRequestNotFoundError(),
            status.HTTP_404_NOT_FOUND,
            "Follow request not found.",
        ),
        (
            "POST",
            "/me/follow-requests/2/decline",
            "decline_follow_request",
            FollowRequestNotFoundError(),
            status.HTTP_404_NOT_FOUND,
            "Follow request not found.",
        ),
        (
            "DELETE",
            "/me/followers/2",
            "remove_follower",
            SelfUnfollowError(),
            status.HTTP_400_BAD_REQUEST,
            "You cannot remove yourself.",
        ),
        (
            "DELETE",
            "/me/followers/2",
            "remove_follower",
            UserNotFoundError(user_id=2),
            status.HTTP_404_NOT_FOUND,
            "User not found.",
        ),
        (
            "DELETE",
            "/me/followers/2",
            "remove_follower",
            NotFollowingError(),
            status.HTTP_404_NOT_FOUND,
            "This user does not follow you.",
        ),
        (
            "DELETE",
            "/2/follow-request",
            "cancel_follow_request",
            UserNotFoundError(user_id=2),
            status.HTTP_404_NOT_FOUND,
            "User not found.",
        ),
        (
            "DELETE",
            "/2/follow-request",
            "cancel_follow_request",
            FollowRequestNotFoundError(),
            status.HTTP_404_NOT_FOUND,
            "Follow request not found.",
        ),
        (
            "GET",
            "/2/relationship",
            "get_relationship",
            UserNotFoundError(user_id=2),
            status.HTTP_404_NOT_FOUND,
            "User not found.",
        ),
        (
            "POST",
            "/2/follow",
            "follow_user",
            FollowRequestAlreadyExistsError(),
            status.HTTP_409_CONFLICT,
            "Follow request already sent.",
        ),
        (
            "GET",
            "/2/playlists/5",
            "read",
            UserNotFoundError(user_id=2),
            status.HTTP_404_NOT_FOUND,
            "User not found.",
        ),
        (
            "GET",
            "/2/playlists/5",
            "ensure_profile_visible",
            PrivateProfileError(),
            status.HTTP_403_FORBIDDEN,
            "This profile is private.",
        ),
        (
            "GET",
            "/2/playlists/5",
            "get_playlist",
            PlaylistNotFoundError(5),
            status.HTTP_404_NOT_FOUND,
            "Playlist not found.",
        ),
    ],
)
def test_domain_errors(
    client: TestClient,
    accounts: Mock,
    playlists: Mock,
    case: tuple[str, str, str, Exception, int, str],
) -> None:
    """Return the documented status and message for each failure.

    Parameters
    ----------
    client : TestClient
        Test client for the application.
    accounts : Mock
        Mock account service.
    playlists : Mock
        Mock playlist service.
    case : tuple[str, str, str, Exception, int, str]
        HTTP operation, service failure and expected response.

    """
    verb, path, method, exc, code, detail = case
    service = playlists if method == "get_playlist" else accounts
    getattr(service, method).side_effect = exc
    response = client.request(verb, BASE + path)
    assert response.status_code == code
    assert response.json()["detail"] == detail


def test_private_follow(client: TestClient, accounts: Mock) -> None:
    """Return a JSON acknowledgement for a newly requested private follow.

    Parameters
    ----------
    client : TestClient
        Test client for the application.
    accounts : Mock
        Mock account service.

    """
    accounts.follow_user.return_value = "requested"
    response = client.post(BASE + "/2/follow")
    assert response.status_code == status.HTTP_202_ACCEPTED
    assert response.json() == {"status": "requested"}


def test_relationship(client: TestClient, accounts: Mock) -> None:
    """Return the viewer's relationship and visibility flags.

    Parameters
    ----------
    client : TestClient
        Test client for the application.
    accounts : Mock
        Mock account service.

    """
    expected = RelationshipRead(
        status="requested", follows_you=True, can_view=False,
    )
    accounts.get_relationship.return_value = expected
    response = client.get(BASE + "/2/relationship")
    assert response.status_code == status.HTTP_200_OK
    assert response.json() == expected.model_dump()


def test_playlist(client: TestClient, accounts: Mock, playlists: Mock) -> None:
    """Check visibility before loading books for the named owner.

    Parameters
    ----------
    client : TestClient
        Test client for the application.
    accounts : Mock
        Mock account service.
    playlists : Mock
        Mock playlist service.

    """
    playlists.get_playlist.return_value = PlaylistDetails(
        id_playlist=5, id_user=2, name="Club", books=[],
    )
    response = client.get(BASE + DETAIL)
    assert response.status_code == status.HTTP_200_OK
    assert response.json()["books"] == []
    accounts.ensure_profile_visible.assert_called_once_with(
        accounts.read.return_value, 1,
    )
    playlists.get_playlist.assert_called_once_with(2, 5)


def test_approved_private_activity(
    client: TestClient,
    accounts: Mock,
    playlists: Mock,
) -> None:
    """Pass an approved follower through all the profile activity routes.

    Parameters
    ----------
    client : TestClient
        Test client for the application.
    accounts : Mock
        Mock account service.
    playlists : Mock
        Mock playlist service.

    """
    owner = User(
        id_user=2, username="bob", email="bob@ensai.fr",
        password_hash="hash", profile_visibility="private",
    )
    accounts.read.return_value = owner
    accounts.get_following.return_value = [owner]
    library = Mock(spec=LibraryService)
    library.list_books.return_value = []
    playlists.list_playlists.return_value = []
    wheels = Mock(spec=GenreWheelService)
    wheels.get_genre_wheel.return_value = GenreWheel(
        id_user=2, is_empty=True, total_books=0,
    )
    stats = Mock(spec=StatsService)
    stats.get_stats.return_value = UserStats(
        books_finished=0, pages_read=0, genres=[], ratings=[],
    )
    app.dependency_overrides[get_library_service] = lambda: library
    app.dependency_overrides[get_genre_wheel_service] = lambda: wheels
    app.dependency_overrides[get_stats_service] = lambda: stats
    for section in ["library", "playlists", "genre-wheel", "stats"]:
        response = client.get(f"{BASE}/2/{section}")
        assert response.status_code == status.HTTP_200_OK
        accounts.ensure_profile_visible.assert_called_with(owner, 1)
