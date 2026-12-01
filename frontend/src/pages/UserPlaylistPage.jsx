import { useState } from 'react';
import { Link, Navigate, useParams } from 'react-router-dom';
import * as usersApi from '../api/users';
import { BookRow } from '../components/books/BookRow';
import { Button } from '../components/ui/Button';
import { Field } from '../components/ui/Field';
import { PageHeader } from '../components/ui/PageHeader';
import { Skeleton } from '../components/ui/Skeleton';
import { EmptyState, ErrorState } from '../components/ui/States';
import { PrivateState, isPrivateError } from '../components/users/PrivateState';
import { useAuth } from '../context/AuthContext';
import { useAsync } from '../hooks/useAsync';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useFollowing } from '../hooks/useFollowing';
import { BOOK_SORTS, sortBooks } from '../utils/books';
import { plural } from '../utils/format';
import page from './Page.module.css';

export function UserPlaylistPage() {
  const { userId, playlistId } = useParams();
  const { user } = useAuth();
  if (Number(userId) === user.id_user) return <Navigate replace to={`/playlists/${playlistId}`} />;
  return <SharedPlaylist key={`${userId}/${playlistId}`} userId={userId} playlistId={playlistId} />;
}

function SharedPlaylist({ userId, playlistId }) {
  const social = useFollowing();
  const owner = useAsync(() => usersApi.getUser(userId), [userId]);
  const { data: playlist, error, loading, reload } = useAsync(
    () => usersApi.getUserPlaylist(userId, playlistId), [userId, playlistId, social.isFollowing(userId)],
  );
  useDocumentTitle(playlist?.name || 'Playlist');
  const [sort, setSort] = useState('title');
  const back = `/users/${userId}?tab=playlists`;
  if ([404, 422].includes(error?.status) || [404, 422].includes(owner.error?.status)) {
    return <EmptyState icon="playlists" title="This playlist doesn't exist" action={<Button to={back}>Back to profile</Button>} />;
  }
  if (owner.error) return <ErrorState error={owner.error} onRetry={owner.reload} />;
  if (loading || owner.loading) return <Skeleton height={160} />;
  if (isPrivateError(error)) {
    if (social.error) return <ErrorState error={social.error} onRetry={social.reload} />;
    return <PrivateState profile={owner.data} social={social} />;
  }
  if (error) return <ErrorState error={error} onRetry={reload} />;
  const books = sortBooks(playlist.books, sort);
  return (
    <>
      <PageHeader title={playlist.name} description={<>By <Link to={back}>{owner.data.username}</Link> · {plural(books.length, 'book')}</>} />
      {books.length === 0 ? <EmptyState icon="playlists" title="This playlist is empty" /> : (
        <>
          <div className={page.toolbar} style={{ justifyContent: 'flex-end' }}>
            <Field as="select" aria-label="Sort books" value={sort} onChange={(e) => setSort(e.target.value)} className={page.sortSelect}>
              {BOOK_SORTS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Field>
          </div>
          <ul className={page.list}>
            {books.map((book) => <BookRow key={book.id_book} book={book} />)}
          </ul>
        </>
      )}
    </>
  );
}
