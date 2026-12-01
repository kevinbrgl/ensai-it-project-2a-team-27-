import { useState } from 'react';
import { Button } from '../ui/Button';
import { ConfirmDialog } from '../ui/ConfirmDialog';

export function FollowButton({ user, social, size = 'sm' }) {
  const [confirm, setConfirm] = useState(false);
  const isPrivate = user.profile_visibility === 'private';
  const props = { size, loading: social.pendingId === user.id_user, disabled: social.loading || Boolean(social.error) || social.pendingId != null };
  if (social.isFollowing(user.id_user)) {
    return (
      <>
        <Button {...props} icon="userCheck" aria-label={`Unfollow ${user.username}`}
          onClick={() => isPrivate ? setConfirm(true) : social.unfollow(user)}>Following</Button>
        <ConfirmDialog open={confirm} title={`Unfollow ${user.username}?`} confirmLabel="Unfollow"
          message="Their profile is private, so you'll need to send a new request to see it again."
          onConfirm={() => social.unfollow(user)} onClose={() => setConfirm(false)} />
      </>
    );
  }
  if (social.isRequested(user.id_user)) {
    return <Button {...props} icon="userCheck" aria-label={`Cancel follow request to ${user.username}`}
      onClick={() => social.cancelRequest(user)}>Requested</Button>;
  }
  return <Button {...props} variant="primary" icon="userPlus" onClick={() => social.follow(user)}
    title={isPrivate ? 'This reader approves new followers.' : undefined}>{isPrivate ? 'Request to follow' : 'Follow'}</Button>;
}
