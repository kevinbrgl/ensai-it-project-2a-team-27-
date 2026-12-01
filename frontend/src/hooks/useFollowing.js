import { useCallback, useState } from 'react';
import * as usersApi from '../api/users';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { useAsync } from './useAsync';

/** The users the current user follows, plus follow / unfollow actions. */
export function useFollowing(includeWheel = false) {
  const { user } = useAuth();
  const toast = useToast();
  const { data, error, loading, reload, setData } = useAsync(async () => {
    const [following, sent] = await Promise.all([
      usersApi.getFollowing(user.id_user, includeWheel),
      usersApi.getSentFollowRequests(),
    ]);
    return { following, requested: sent.map((item) => item.user) };
  }, [user.id_user, includeWheel]);
  const [pendingId, setPendingId] = useState(null);
  const { following = [], requested = [] } = data || {};

  const follow = useCallback(
    async (target) => {
      setPendingId(target.id_user);
      try {
        const result = await usersApi.followUser(target.id_user);
        if (result?.status === 'requested') {
          setData((state) => ({ ...state, requested: [target, ...state.requested] }));
          toast.success(`Follow request sent to ${target.username}.`);
        } else {
          setData((state) => ({ ...state, following: [target, ...state.following] }));
          toast.success(`You now follow ${target.username}.`);
        }
      } catch (err) {
        toast.error(err.message);
      } finally {
        setPendingId(null);
      }
    },
    [setData, toast],
  );

  const unfollow = useCallback(
    async (target) => {
      setPendingId(target.id_user);
      try {
        await usersApi.unfollowUser(target.id_user);
        setData((state) => ({ ...state, following: state.following.filter((u) => u.id_user !== target.id_user) }));
        toast.success(`You unfollowed ${target.username}.`);
      } catch (err) {
        toast.error(err.message);
      } finally {
        setPendingId(null);
      }
    },
    [setData, toast],
  );

  const cancelRequest = async (target) => {
    setPendingId(target.id_user);
    try {
      await usersApi.cancelFollowRequest(target.id_user);
      setData((state) => ({ ...state, requested: state.requested.filter((u) => u.id_user !== target.id_user) }));
      toast.success('Follow request cancelled.');
    } catch (err) {
      toast.error(err.message);
    } finally {
      setPendingId(null);
    }
  };

  const isFollowing = (id) => following.some((u) => u.id_user === Number(id));
  const isRequested = (id) => requested.some((u) => u.id_user === Number(id));
  return { following, requested, loading, error, reload, follow, unfollow, cancelRequest, isFollowing, isRequested, pendingId };
}
