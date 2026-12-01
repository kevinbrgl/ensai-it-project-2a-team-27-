import { EmptyState } from '../ui/States';
import { FollowButton } from './FollowButton';

export function isPrivateError(error) {
  return error?.status === 403 && error.message === 'This profile is private.';
}

export function PrivateState({ profile, social }) {
  const name = profile.username;
  const requested = social.isRequested(profile.id_user);
  return (
    <EmptyState icon="lock" title={`${name}'s profile is private`}
      action={!social.isFollowing(profile.id_user) && <FollowButton user={profile} social={social} />}>
      {requested
        ? `Your follow request is pending. You'll see their profile once ${name} accepts it.`
        : 'Send a follow request to see their library, playlists, genre wheel and stats. Their reviews stay public.'}
    </EmptyState>
  );
}
