import { useState } from 'react';
import { Link, useOutletContext, useParams } from 'react-router-dom';
import { getBook } from '../api/books';
import { listUserReviews } from '../api/reviews';
import * as usersApi from '../api/users';
import { ModerationMenu } from '../components/admin/ModerationMenu';
import { BookGrid, BookGridSkeleton } from '../components/books/BookGrid';
import { ReviewItem } from '../components/reviews/ReviewItem';
import { GenreWheel } from '../components/stats/GenreWheel';
import { GenreWheelAvatar } from '../components/stats/GenreWheelAvatar';
import { StatsPanels } from '../components/stats/StatsPanels';
import { FollowButton } from '../components/users/FollowButton';
import { FollowRequestList } from '../components/users/FollowRequestList';
import { PrivateState, isPrivateError } from '../components/users/PrivateState';
import { ConfirmDialog } from '../components/ui/ConfirmDialog';
import { useToast } from '../context/ToastContext';
import { UserRow } from '../components/users/UserRow';
import { Button } from '../components/ui/Button';
import { SegmentedControl } from '../components/ui/SegmentedControl';
import { Skeleton } from '../components/ui/Skeleton';
import { EmptyState, ErrorState } from '../components/ui/States';
import { useAuth } from '../context/AuthContext';
import { useAsync } from '../hooks/useAsync';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useFollowing } from '../hooks/useFollowing';
import { useSearchParamState } from '../hooks/useSearchParamState';
import { STATUS_LABELS } from '../utils/format';
import page from './Page.module.css';
import styles from './UserPage.module.css';

const LIBRARY_FILTERS = [
  { value: 'all', label: 'All' },
  { value: 'READING', label: STATUS_LABELS.READING },
  { value: 'WANT_TO_READ', label: STATUS_LABELS.WANT_TO_READ },
  { value: 'COMPLETED', label: STATUS_LABELS.COMPLETED },
  { value: 'ABANDONED', label: STATUS_LABELS.ABANDONED },
];

export function UserPage() {
  const { userId } = useParams();
  return <ReaderProfile key={userId} id={Number(userId)} />;
}

function ReaderProfile({ id }) {
  const { user: me } = useAuth();
  const social = useFollowing();
  const isMe = id === me.id_user;
  const [requestedTab, setTab] = useSearchParamState('tab', 'library');

  const validId = Number.isInteger(id) && id > 0;
  const followsThem = social.isFollowing(id);
  const followers = useAsync(() => usersApi.getFollowers(id), [id, followsThem], { skip: !validId });
  const publicFollowing = useAsync(() => usersApi.getFollowing(id), [id], { skip: isMe || !validId });
  const following = isMe ? { ...social, data: social.following } : publicFollowing;
  const fetched = useAsync(() => usersApi.getUser(id), [id], { skip: isMe || !validId });

  const profile = isMe ? me : fetched.data || usersApi.getKnownUser(id);
  const name = profile?.username || `Reader #${id}`;
  // Your own library stays visible to you when your profile is private.
  const isPrivate = !isMe && profile?.profile_visibility === 'private' && !followsThem;
  const accountWheel = useOutletContext();
  const requests = accountWheel?.requests;
  const readerWheel = useAsync(() => usersApi.getUserGenreWheel(id), [id, followsThem], {
    skip: isMe || !validId || !profile || isPrivate,
  });
  const wheel = isMe ? accountWheel : readerWheel;
  useDocumentTitle(name);

  if (!validId || followers.error?.status === 404 || fetched.error?.status === 404) {
    return (
      <EmptyState icon="users" title="This reader doesn’t exist" action={<Button to="/readers">Find readers</Button>}>
        The account may have been deleted.
      </EmptyState>
    );
  }

  if (fetched.error) return <ErrorState error={fetched.error} onRetry={fetched.reload} title="Reader profile didn’t load" />;
  if (!isMe && profile?.profile_visibility === 'private' && social.error) return <ErrorState error={social.error} onRetry={social.reload} />;
  if (!isMe && (fetched.loading || (isPrivate && social.loading))) return <ListSkeleton />;

  const tabs = [
    { value: 'library', label: 'Library' },
    { value: 'reviews', label: 'Reviews' },
    { value: 'playlists', label: 'Playlists' },
    { value: 'genre-wheel', label: 'Genre wheel' },
    { value: 'stats', label: 'Stats' },
    { value: 'followers', label: 'Followers', count: followers.data?.length },
    { value: 'following', label: 'Following', count: following.data?.length },
    ...(isMe ? [{ value: 'requests', label: 'Requests', count: requests?.data?.length }] : []),
  ];
  const tab = tabs.some((item) => item.value === requestedTab) ? requestedTab : 'library';

  return (
    <>
      <header className={styles.header}>
        <GenreWheelAvatar user={profile} wheel={wheel.error ? null : wheel.data} size={88} />
        <div className={styles.identity}>
          <h1>{name}</h1>
          {profile?.bio && <p className={styles.bio}>{profile.bio}</p>}
        </div>
        <div className={styles.headerAction}>
          {isMe ? (
            <Button icon="settings" to="/settings">
              Edit profile
            </Button>
          ) : (
            <>
              <FollowButton user={profile} social={social} size="md" />
              {me.is_admin && <ModerationMenu user={profile} />}
            </>
          )}
        </div>
      </header>

      <div className={styles.tabs}>
        <SegmentedControl label="Profile sections" options={tabs} value={tab} onChange={setTab} />
      </div>

      {isPrivate && ['library', 'playlists', 'genre-wheel', 'stats'].includes(tab) && <PrivateState profile={profile} social={social} />}
      {!isPrivate && tab === 'library' && <UserLibrary key={String(followsThem)} id={id} profile={profile} social={social} />}
      {tab === 'reviews' && <UserReviews id={id} isMe={isMe} />}
      {!isPrivate && tab === 'playlists' && <UserPlaylists key={String(followsThem)} id={id} isMe={isMe} profile={profile} social={social} />}
      {!isPrivate && tab === 'genre-wheel' && <GenreWheel user={profile} state={wheel} />}
      {!isPrivate && tab === 'stats' && <UserStats id={id} isMe={isMe} name={name} social={social} profile={profile} />}
      {isMe && tab === 'requests' && <FollowRequestList requests={requests} followers={followers} />}
      {tab === 'followers' && <PeopleList canRemove={isMe} state={followers} social={social} meId={me.id_user} empty={`Nobody follows ${isMe ? 'you' : name} yet.`} />}
      {tab === 'following' && <PeopleList state={following} social={social} meId={me.id_user} empty={`${isMe ? 'You don’t' : `${name} doesn’t`} follow anyone yet.`} />}
    </>
  );
}

function UserLibrary({ id, profile, social }) {
  const [status, setStatus] = useSearchParamState('status', 'all');
  const { data, error, loading, reload } = useAsync(
    () => usersApi.getUserLibrary(id, status === 'all' ? undefined : status),
    [id, status],
  );
  // The profile may have become private after this page was loaded.
  if (isPrivateError(error)) return <PrivateState profile={profile} social={social} />;
  return (
    <>
      <div className={page.toolbar}>
        <SegmentedControl label="Reading status" size="sm" options={LIBRARY_FILTERS} value={status} onChange={setStatus} />
      </div>
      {error && <ErrorState error={error} onRetry={reload} />}
      {!error && loading && <BookGridSkeleton count={6} />}
      {!error && !loading && data?.length === 0 && <EmptyState icon="library" title="No books here" />}
      {!error && !loading && data?.length > 0 && <BookGrid books={data} />}
    </>
  );
}

async function loadReviewsWithBooks(id) {
  const reviews = await listUserReviews(id);
  const books = await Promise.all(reviews.map((r) => getBook(r.id_book).catch(() => null)));
  return reviews.map((review, i) => ({ review, book: books[i] }));
}

function UserReviews({ id, isMe }) {
  const { data, error, loading, reload } = useAsync(() => loadReviewsWithBooks(id), [id]);
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (loading) return <ListSkeleton />;
  if (!data.length) return <EmptyState icon="star" title="No reviews yet" />;
  return (
    <div className={styles.reviews}>
      {data.map(({ review, book }) => (
        <ReviewItem
          key={review.id_review}
          review={review}
          isMine={isMe}
          heading={
            <Link to={`/books/${review.id_book}`} className={styles.reviewBook}>
              {book?.title || 'Book'}
              {book?.author && <span className={styles.reviewAuthor}> · {book.author.split(',')[0]}</span>}
            </Link>
          }
        />
      ))}
    </div>
  );
}

function UserPlaylists({ id, isMe, profile, social }) {
  const { data, error, loading, reload } = useAsync(() => usersApi.getUserPlaylists(id), [id]);
  if (isPrivateError(error)) return <PrivateState profile={profile} social={social} />;
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (loading) return <ListSkeleton />;
  if (!data.length) return <EmptyState icon="playlists" title="No playlists yet" />;
  return (
    <ul className={`${page.list} ${styles.playlists}`}>
      {data.map((playlist) => (
        <li key={playlist.id_playlist}>
          <Link to={isMe ? `/playlists/${playlist.id_playlist}` : `/users/${id}/playlists/${playlist.id_playlist}`} className={styles.playlistLink}>
            {playlist.name}
          </Link>
        </li>
      ))}
    </ul>
  );
}

function UserStats({ id, isMe, name, social, profile }) {
  const followsThem = social.isFollowing(id);
  const { data, error, loading, reload } = useAsync(
    () => (isMe ? usersApi.getMyStats() : usersApi.getUserStats(id)),
    [id, isMe, followsThem],
  );
  if (isPrivateError(error)) return <PrivateState profile={profile} social={social} />;
  if (error?.status === 403) {
    return (
      <EmptyState
        icon="chart"
        title={`Follow ${name} to see their stats`}
        action={<FollowButton user={profile} social={social} size="md" />}
      >
        Reading statistics are only shared with followers.
      </EmptyState>
    );
  }
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (loading) return <Skeleton height={200} radius="var(--radius-lg)" />;
  return <StatsPanels stats={data} />;
}

function PeopleList({ state, social, meId, empty, canRemove }) {
  const [selected, setSelected] = useState(null);
  const toast = useToast();
  const remove = async () => {
    try {
      await usersApi.removeFollower(selected.id_user);
      state.reload();
    } catch (error) {
      toast.error(error.message);
    }
  };
  if (state.error) return <ErrorState error={state.error} onRetry={state.reload} />;
  if (state.loading) return <ListSkeleton />;
  if (!state.data.length) return <p className={page.muted}>{empty}</p>;
  return (
    <>
      <ul className={`${page.list} ${styles.people}`}>
        {state.data.map((u) => (
          <UserRow key={u.id_user} user={u} action={u.id_user !== meId && (
            <div className={styles.rowActions}>
              <FollowButton user={u} social={social} />
              {canRemove && <Button size="sm" onClick={() => setSelected(u)} aria-label={`Remove ${u.username} from followers`}>Remove</Button>}
            </div>
          )} />
        ))}
      </ul>
      <ConfirmDialog open={Boolean(selected)} title={`Remove ${selected?.username} from your followers?`}
        message="They won't see your private profile anymore." confirmLabel="Remove" onConfirm={remove} onClose={() => setSelected(null)} />
    </>
  );
}

function ListSkeleton() {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
      {[0, 1, 2].map((i) => (
        <Skeleton key={i} height={56} />
      ))}
    </div>
  );
}
