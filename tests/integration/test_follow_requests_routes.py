"""Exercise private access transitions and shared playlist ownership."""

import pytest
from fastapi import status
from fastapi.testclient import TestClient

from src.dao.books_dao import BookDAO
from src.models.books import BookCreate
from tests.integration.conftest import register_and_login

USERS = "/api/users"
INBOX = USERS + "/me/follow-requests"
SETTINGS = USERS + "/me/settings"
PLAYLISTS = "/api/playlists"
UNKNOWN_ID = 999_999_999
type Reader = tuple[dict[str, str], int]


@pytest.fixture
def alice(client: TestClient) -> Reader:
    """Sign in as the requester.

    Parameters
    ----------
    client : TestClient
        Test client for the application.

    Returns
    -------
    Reader
        Authorization headers and the reader's user ID.

    """
    return register_and_login(client, "alice")


@pytest.fixture
def bob(client: TestClient) -> Reader:
    """Sign in as the private profile owner.

    Parameters
    ----------
    client : TestClient
        Test client for the application.

    Returns
    -------
    Reader
        Authorization headers and the reader's user ID.

    """
    headers, target = register_and_login(client, "bob")
    response = client.patch(
        SETTINGS, headers=headers, json={"profile_visibility": "private"},
    )
    assert response.status_code == status.HTTP_200_OK
    return headers, target


def test_private_access(
    client: TestClient, alice: Reader, bob: Reader, book_dao: BookDAO,
) -> None:
    """Approval unlocks all activity and wheel previews for the requester.

    Parameters
    ----------
    client : TestClient
        Test client for the application.
    alice : Reader
        Requester credentials and ID.
    bob : Reader
        Private profile owner's credentials and ID.
    book_dao : BookDAO
        Book DAO used to populate the reader's playlist.

    """
    viewer, requester = alice
    owner, target = bob
    profile = f"{USERS}/{target}"
    name = client.get(profile, headers=viewer).json()["username"]
    query = {"username": name, "include_genre_wheel": "true"}
    playlist = client.post(
        PLAYLISTS, headers=owner, json={"name": "Book club"},
    ).json()["id_playlist"]
    book = book_dao.create(BookCreate(title="Kindred"))
    client.post(
        f"{PLAYLISTS}/{playlist}/books",
        headers=owner,
        json={"id_book": book.id_book},
    )
    sections = [
        "library",
        "playlists",
        f"playlists/{playlist}",
        "genre-wheel",
        "stats",
    ]
    relation = profile + "/relationship"
    assert client.get(relation, headers=viewer).json() == {
        "status": "none",
        "can_view": False,
        "follows_you": False,
    }
    response = client.post(profile + "/follow", headers=viewer)
    assert response.status_code == status.HTTP_202_ACCEPTED
    assert response.json() == {"status": "requested"}
    assert client.get(relation, headers=viewer).json()["status"] == "requested"
    assert (
        client.post(profile + "/follow", headers=viewer).json()["detail"]
        == "Follow request already sent."
    )
    for section in sections:
        assert (
            client.get(f"{profile}/{section}", headers=viewer).status_code
            == status.HTTP_403_FORBIDDEN
        )
    assert (
        "genre_wheel"
        not in client.get(
            USERS + "/search", params=query, headers=viewer,
        ).json()[0]
    )
    for path, headers, other in [
        (INBOX, owner, requester),
        (INBOX + "/sent", viewer, target),
    ]:
        (item,) = client.get(path, headers=headers).json()
        assert "email" not in item["user"]
        assert item["user"]["id_user"] == other
    accepted = client.post(f"{INBOX}/{requester}/accept", headers=owner)
    assert accepted.status_code == status.HTTP_204_NO_CONTENT
    for section in sections:
        assert (
            client.get(f"{profile}/{section}", headers=viewer).status_code
            == status.HTTP_200_OK
        )
    assert (
        client.get(f"{profile}/playlists/{playlist}", headers=viewer).json()[
            "books"
        ][0]["title"]
        == book.title
    )
    assert (
        "genre_wheel"
        in client.get(USERS + "/search", params=query, headers=viewer).json()[
            0
        ]
    )
    assert client.get(relation, headers=viewer).json() == {
        "status": "following",
        "can_view": True,
        "follows_you": False,
    }
    assert client.get(INBOX, headers=owner).json() == []
    assert (
        client.get(profile + "/followers", headers=viewer).json()[0]["id_user"]
        == requester
    )
    duplicate = client.post(profile + "/follow", headers=viewer)
    assert duplicate.status_code == status.HTTP_409_CONFLICT
    assert duplicate.json()["detail"] == "Already following this user."


def test_decline_and_cancel(
    client: TestClient, alice: Reader, bob: Reader,
) -> None:
    """Only the recipient can decline, and the sender can cancel or retry.

    Parameters
    ----------
    client : TestClient
        Test client for the application.
    alice : Reader
        Requester credentials and ID.
    bob : Reader
        Private profile owner's credentials and ID.

    """
    viewer, requester = alice
    owner, target = bob
    outsider, _ = register_and_login(client, "carol")
    profile = f"{USERS}/{target}"
    client.post(profile + "/follow", headers=viewer)
    assert (
        client.post(
            f"{INBOX}/{requester}/accept", headers=outsider,
        ).status_code
        == status.HTTP_404_NOT_FOUND
    )
    assert (
        client.post(f"{INBOX}/{requester}/decline", headers=owner).status_code
        == status.HTTP_204_NO_CONTENT
    )
    assert (
        client.get(profile + "/library", headers=viewer).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert client.get(profile + "/followers", headers=owner).json() == []
    assert (
        client.post(profile + "/follow", headers=viewer).status_code
        == status.HTTP_202_ACCEPTED
    )
    assert (
        client.delete(profile + "/follow-request", headers=viewer).status_code
        == status.HTTP_204_NO_CONTENT
    )
    assert client.get(INBOX, headers=owner).json() == []
    assert (
        client.delete(profile + "/follow-request", headers=viewer).status_code
        == status.HTTP_404_NOT_FOUND
    )


@pytest.mark.parametrize("remove", [False, True])
def test_revoke(
    client: TestClient, alice: Reader, bob: Reader, *, remove: bool,
) -> None:
    """Unfollowing or removing a follower immediately revokes access.

    Parameters
    ----------
    client : TestClient
        Test client for the application.
    alice : Reader
        Requester credentials and ID.
    bob : Reader
        Private profile owner's credentials and ID.
    remove : bool
        Whether access is revoked by the owner.

    """
    viewer, requester = alice
    owner, target = bob
    profile = f"{USERS}/{target}"
    client.post(profile + "/follow", headers=viewer)
    client.post(f"{INBOX}/{requester}/accept", headers=owner)
    if remove:
        response = client.delete(
            f"{USERS}/me/followers/{requester}", headers=owner,
        )
    else:
        response = client.delete(profile + "/follow", headers=viewer)
    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert (
        client.get(profile + "/library", headers=viewer).status_code
        == status.HTTP_403_FORBIDDEN
    )


def test_visibility_switch(
    client: TestClient, alice: Reader, bob: Reader,
) -> None:
    """Approve pending requests and retain followers across privacy changes.

    Parameters
    ----------
    client : TestClient
        Test client for the application.
    alice : Reader
        Requester credentials and ID.
    bob : Reader
        Private profile owner's credentials and ID.

    """
    owner, target = bob
    carol = register_and_login(client, "carol")
    profile = f"{USERS}/{target}"
    for headers, _ in [alice, carol]:
        client.post(profile + "/follow", headers=headers)
    client.patch(
        SETTINGS, headers=owner, json={"profile_visibility": "public"},
    )
    assert client.get(INBOX, headers=owner).json() == []
    followers = client.get(profile + "/followers", headers=owner).json()
    assert {row["id_user"] for row in followers} == {alice[1], carol[1]}
    client.delete(profile + "/follow", headers=carol[0])
    client.patch(
        SETTINGS, headers=owner, json={"profile_visibility": "private"},
    )
    assert (
        client.get(profile + "/library", headers=alice[0]).status_code
        == status.HTTP_200_OK
    )
    assert (
        client.get(profile + "/library", headers=carol[0]).status_code
        == status.HTTP_403_FORBIDDEN
    )


def test_shared_playlist(
    client: TestClient, alice: Reader, book_dao: BookDAO,
) -> None:
    """Show both books of a public playlist and reject wrong-owner lookups.

    Parameters
    ----------
    client : TestClient
        Test client for the application.
    alice : Reader
        Requester credentials and ID.
    book_dao : BookDAO
        Book DAO used to populate the reader's playlist.

    """
    owner, target = register_and_login(client, "public")
    viewer, requester = alice
    playlist = client.post(
        PLAYLISTS, headers=owner, json={"name": "August"},
    ).json()["id_playlist"]
    titles = {"Dune", "Persuasion"}
    for title in titles:
        book = book_dao.create(BookCreate(title=title))
        client.post(
            f"{PLAYLISTS}/{playlist}/books",
            headers=owner,
            json={"id_book": book.id_book},
        )
    detail = client.get(
        f"{USERS}/{target}/playlists/{playlist}", headers=viewer,
    )
    assert detail.status_code == status.HTTP_200_OK
    assert {book["title"] for book in detail.json()["books"]} == titles
    for uid, pid in [(requester, playlist), (target, UNKNOWN_ID)]:
        assert (
            client.get(
                f"{USERS}/{uid}/playlists/{pid}", headers=viewer,
            ).status_code
            == status.HTTP_404_NOT_FOUND
        )
