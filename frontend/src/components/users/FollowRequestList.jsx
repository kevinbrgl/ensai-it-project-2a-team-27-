import { useState } from 'react';
import { acceptFollowRequest, declineFollowRequest } from '../../api/users';
import { useToast } from '../../context/ToastContext';
import { formatDate } from '../../utils/format';
import { Button } from '../ui/Button';
import { EmptyState, ErrorState } from '../ui/States';
import { Skeleton } from '../ui/Skeleton';
import { UserRow } from './UserRow';
import page from '../../pages/Page.module.css';
import styles from '../../pages/UserPage.module.css';

const relative = new Intl.RelativeTimeFormat('en', { numeric: 'auto' });

export function FollowRequestList({ requests, followers }) {
  const toast = useToast();
  const [openedAt] = useState(Date.now);
  async function resolve(item, accept) {
    const id = item.user.id_user;
    requests.setData((list) => list.filter((entry) => entry.user.id_user !== id));
    if (accept) followers.setData((list = []) => [item.user, ...list]);
    try {
      if (accept) {
        await acceptFollowRequest(id);
        followers.reload();
      } else {
        await declineFollowRequest(id);
      }
      requests.setData((list) => list.filter((entry) => entry.user.id_user !== id));
    } catch (error) {
      requests.setData((list) => [...list.filter((entry) => entry.user.id_user !== id), item]
        .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at)));
      if (accept) followers.setData((list = []) => list.filter((user) => user.id_user !== id));
      toast.error(error.message);
    }
  }

  if (requests.error) return <ErrorState error={requests.error} onRetry={requests.reload} />;
  if (requests.loading) return <Skeleton height={64} />;
  if (!requests.data.length) return <EmptyState icon="users" title="No pending follow requests." />;
  return (
    <ul className={`${page.list} ${styles.people}`}>
      {requests.data.map((item) => {
        const days = Math.min(0, Math.ceil((Date.parse(item.created_at) - openedAt) / 86400000));
        return <UserRow key={item.user.id_user} user={item.user}
          detail={<time dateTime={item.created_at} title={formatDate(item.created_at)}>{relative.format(days, 'day')}</time>}
          action={<div className={styles.rowActions}>
            <Button size="sm" variant="primary" aria-label={`Accept request from ${item.user.username}`}
              onClick={() => resolve(item, true)}>Accept</Button>
            <Button size="sm" aria-label={`Decline request from ${item.user.username}`}
              onClick={() => resolve(item, false)}>Decline</Button>
          </div>} />;
      })}
    </ul>
  );
}
