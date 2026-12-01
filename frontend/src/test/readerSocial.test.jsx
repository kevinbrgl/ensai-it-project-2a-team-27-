import { useState } from 'react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { act, render, renderHook, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import * as api from '../api/users';
import { FollowButton } from '../components/users/FollowButton';
import { FollowRequestList } from '../components/users/FollowRequestList';
import { useFollowing } from '../hooks/useFollowing';
import { UserPage } from '../pages/UserPage';
import { UserPlaylistPage } from '../pages/UserPlaylistPage';

vi.mock('../api/users');
vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ user: { id_user: 1, username: 'Alice' } }) }));
vi.mock('../context/LibraryContext', () => ({ useLibrary: () => ({ get: () => null }) }));
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
vi.mock('../context/ToastContext', () => ({ useToast: () => toast }));

const bob = { id_user: 2, username: 'Bob', profile_visibility: 'private' };
const books = [{ id_book: 7, title: 'Kindred' }, { id_book: 3, title: 'Dune' }];

beforeEach(() => {
  vi.resetAllMocks();
  api.getFollowing.mockResolvedValue([]);
  api.getFollowers.mockResolvedValue([]);
  api.getSentFollowRequests.mockResolvedValue([]);
  api.getUser.mockResolvedValue(bob);
  api.getUserGenreWheel.mockResolvedValue({ is_empty: true, segments: [] });
});

it.each([
  ['none', 'public', 'Follow', 'follow'],
  ['none', 'private', 'Request to follow', 'follow'],
  ['requested', 'private', 'Requested', 'cancelRequest'],
  ['following', 'public', 'Following', 'unfollow'],
  ['following', 'private', 'Following', 'unfollow'],
])('renders %s for a %s reader and handles its action', async (state, visibility, label, action) => {
  const target = { ...bob, profile_visibility: visibility };
  const social = {
    isFollowing: () => state === 'following', isRequested: () => state === 'requested',
    follow: vi.fn(), unfollow: vi.fn(), cancelRequest: vi.fn(),
  };
  render(<FollowButton user={target} social={social} />);
  await userEvent.click(screen.getByText(label));
  if (state === 'following' && visibility === 'private') {
    expect(social.unfollow).not.toHaveBeenCalled();
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Unfollow' }));
  }
  expect(social[action]).toHaveBeenCalledWith(target);
});

it.each([true, false])('stores the API follow result (requested=%s)', async (requested) => {
  api.followUser.mockResolvedValue(requested ? { status: 'requested' } : null);
  const { result } = renderHook(() => useFollowing());
  await waitFor(() => expect(result.current.loading).toBe(false));
  await act(() => result.current.follow(bob));
  expect(result.current.isRequested(2)).toBe(requested);
  expect(result.current.isFollowing(2)).toBe(!requested);
});

function Requests() {
  const [data, setData] = useState([{ user: bob, created_at: '2026-01-02T00:00:00Z' }]);
  const [followers, setFollowers] = useState([]);
  return <MemoryRouter>
    <output aria-label="Follower count">{followers.length}</output>
    <FollowRequestList requests={{ data, setData }} followers={{ setData: setFollowers, reload: vi.fn() }} />
  </MemoryRouter>;
}

it.each([true, false])('updates requests and follower count optimistically (accepted=%s)', async (succeeds) => {
  const pending = Promise.withResolvers();
  api.acceptFollowRequest.mockReturnValue(pending.promise);
  render(<Requests />);
  await userEvent.click(screen.getByRole('button', { name: 'Accept request from Bob' }));
  expect(api.acceptFollowRequest).toHaveBeenCalledWith(bob.id_user);
  expect(screen.queryByRole('link', { name: /Bob/ })).not.toBeInTheDocument();
  expect(screen.getByLabelText('Follower count')).toHaveTextContent('1');
  await act(async () => {
    if (succeeds) pending.resolve();
    else pending.reject(new Error('Please retry'));
  });
  if (succeeds) {
    expect(screen.getByText('No pending follow requests.')).toBeInTheDocument();
  } else {
    expect(screen.getByRole('link', { name: /Bob/ })).toBeVisible();
    expect(screen.getByLabelText('Follower count')).toHaveTextContent('0');
    expect(toast.error).toHaveBeenCalledWith('Please retry');
  }
});

function openPlaylist() {
  return render(<MemoryRouter initialEntries={['/users/2/playlists/8']}>
    <Routes><Route path="/users/:userId/playlists/:playlistId" element={<UserPlaylistPage />} /></Routes>
  </MemoryRouter>);
}

it('opens a read-only playlist with book and owner links', async () => {
  api.getUserPlaylist.mockResolvedValue({ name: 'Book club', books });
  openPlaylist();
  expect(await screen.findByRole('heading', { name: 'Book club' })).toBeVisible();
  expect(screen.getByRole('link', { name: 'Dune' })).toHaveAttribute('href', '/books/3');
  expect(screen.getByRole('link', { name: 'Kindred' })).toHaveAttribute('href', '/books/7');
  expect(screen.getByRole('link', { name: 'Bob' })).toHaveAttribute('href', '/users/2?tab=playlists');
  expect(screen.queryByText('Rename')).not.toBeInTheDocument();
});

it('shows a private playlist visitor their pending request', async () => {
  api.getUserPlaylist.mockRejectedValue(Object.assign(new Error('This profile is private.'), { status: 403 }));
  api.getSentFollowRequests.mockResolvedValue([{ user: bob }]);
  openPlaylist();
  expect(await screen.findByText(/Your follow request is pending/)).toBeVisible();
  expect(screen.getByRole('button', { name: 'Cancel follow request to Bob' })).toBeVisible();
});

it('shows an approved follower the private library', async () => {
  api.getFollowing.mockResolvedValue([bob]);
  api.getUserLibrary.mockResolvedValue(books);
  render(<MemoryRouter initialEntries={['/users/2']}>
    <Routes><Route path="/users/:userId" element={<UserPage />} /></Routes>
  </MemoryRouter>);
  expect(await screen.findByRole('heading', { name: 'Kindred' })).toBeVisible();
  expect(screen.queryByText("Bob's profile is private")).not.toBeInTheDocument();
});
