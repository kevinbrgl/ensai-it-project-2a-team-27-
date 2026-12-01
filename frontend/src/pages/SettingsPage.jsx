import { useOutletContext } from 'react-router-dom';
import { useState } from 'react';
import { changePassword, getFollowRequests, getMyProfile, updateMe, updateSettings } from '../api/users';
import { Avatar } from '../components/ui/Avatar';
import { Button } from '../components/ui/Button';
import { Field } from '../components/ui/Field';
import { PageHeader } from '../components/ui/PageHeader';
import { SegmentedControl } from '../components/ui/SegmentedControl';
import { Skeleton } from '../components/ui/Skeleton';
import { ErrorState } from '../components/ui/States';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useAsync } from '../hooks/useAsync';
import { collectErrors, validateEmail, validatePassword, validateUrl, validateUsername } from '../utils/validation';
import page from './Page.module.css';
import styles from './SettingsPage.module.css';

const THEME_OPTIONS = [
  { value: 'day', label: 'Day' },
  { value: 'night', label: 'Night' },
];

const VISIBILITY_OPTIONS = [
  { value: 'public', label: 'Public' },
  { value: 'private', label: 'Private' },
];

export function SettingsPage() {
  useDocumentTitle('Settings');
  const { user } = useAuth();
  const profile = useAsync(getMyProfile, [user.id_user]);

  return (
    <>
      <PageHeader title="Account settings" />
      <div className={styles.layout}>
        {profile.loading ? (
          <div aria-busy="true" aria-label="Loading profile"><Skeleton height={260} /></div>
        ) : profile.error ? (
          <ErrorState title="Your profile didn’t load" error={profile.error} onRetry={profile.reload} />
        ) : (
          <ProfileForm key={user.id_user} user={profile.data} onSaved={profile.setData} />
        )}
        <PreferencesForm />
        <PasswordForm />
      </div>
    </>
  );
}

function ProfileForm({ user, onSaved }) {
  const { setUser } = useAuth();
  const toast = useToast();
  const initial = {
    username: user.username,
    email: user.email,
    bio: user.bio || '',
    profile_picture: user.profile_picture || '',
  };
  const [values, setValues] = useState(initial);
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);

  // PATCH /users/me only receives the fields that actually changed.
  const changes = Object.fromEntries(
    Object.entries(values)
      .map(([key, value]) => [key, key === 'username' || key === 'email' ? value.trim() : value])
      .filter(([key, value]) => value !== initial[key]),
  );
  const dirty = Object.keys(changes).length > 0;

  const update = (field) => (event) => {
    setValues((v) => ({ ...v, [field]: event.target.value }));
    setErrors((e) => ({ ...e, [field]: undefined }));
  };

  const submit = async (event) => {
    event.preventDefault();
    const found = collectErrors({
      username: validateUsername(values.username),
      email: validateEmail(values.email),
      profile_picture: validateUrl(values.profile_picture),
    });
    setErrors(found);
    if (Object.keys(found).length || !dirty) return;

    setBusy(true);
    try {
      const updated = await updateMe(changes);
      onSaved(updated);
      setUser((current) => ({ ...current, ...updated }));
      setValues({ username: updated.username, email: updated.email, bio: updated.bio || '', profile_picture: updated.profile_picture || '' });
      toast.success('Profile saved.');
    } catch (err) {
      if (err.status === 409) {
        setErrors(err.message.startsWith('Email') ? { email: 'This email is already used.' } : { username: 'This username is taken.' });
      } else if (err.status === 422) {
        setErrors(err.fieldErrors);
      } else {
        toast.error(err.message);
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className={`${page.card} ${styles.form}`} onSubmit={submit} noValidate>
      <div className={styles.formHeader}>
        <Avatar user={{ ...user, profile_picture: validateUrl(values.profile_picture) ? null : values.profile_picture }} size={56} />
        <div>
          <h2 className={styles.title}>Profile</h2>
          <p className={styles.text}>Other readers see your username, picture and bio.</p>
        </div>
      </div>
      <div className={styles.row}>
        <Field label="Username" value={values.username} onChange={update('username')} error={errors.username} maxLength={30} autoComplete="username" />
        <Field label="Email" type="email" value={values.email} onChange={update('email')} error={errors.email} autoComplete="email" />
      </div>
      <Field
        as="textarea"
        label="Bio"
        value={values.bio}
        onChange={update('bio')}
        placeholder="A few words about what you like to read"
        rows={3}
      />
      <Field
        label="Profile picture"
        type="url"
        value={values.profile_picture}
        onChange={update('profile_picture')}
        error={errors.profile_picture}
        placeholder="https://…"
        hint="Link to an image (max 255 characters)."
        maxLength={255}
      />
      <div className={styles.actions}>
        {dirty && (
          <Button variant="ghost" onClick={() => setValues(initial)} disabled={busy}>
            Discard changes
          </Button>
        )}
        <Button type="submit" variant="primary" loading={busy} disabled={!dirty}>
          Save profile
        </Button>
      </div>
    </form>
  );
}

function PreferencesForm() {
  const { requests } = useOutletContext();
  const { user, setUser } = useAuth();
  const toast = useToast();
  const [saving, setSaving] = useState(false);

  // Saved on change; applied optimistically so the theme switches at once.
  const save = async (field, value) => {
    if (saving || user[field] === value) return;
    const previous = user[field];
    setSaving(true);
    setUser((current) => ({ ...current, [field]: value }));
    try {
      const publishing = field === 'profile_visibility' && previous === 'private' && value === 'public';
      const pending = publishing && (await getFollowRequests()).length > 0;
      const updated = await updateSettings({ [field]: value });
      setUser((current) => ({ ...current, [field]: updated[field] }));
      if (publishing) requests.reload();
      toast.success(pending ? 'Pending follow requests were accepted.' : 'Preferences saved.');
    } catch (err) {
      setUser((current) => ({ ...current, [field]: previous }));
      toast.error(err.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <fieldset className={`${page.card} ${styles.form}`} disabled={saving} aria-labelledby="preferences-title" aria-busy={saving}>
      <div>
        <h2 id="preferences-title" className={styles.title}>Preferences</h2>
        <p className={styles.text}>Changes are saved right away.</p>
      </div>
      <div className={styles.setting}>
        <div>
          <h3 className={styles.settingLabel}>Theme</h3>
          <p className={styles.text}>Night is easier on the eyes in the dark.</p>
        </div>
        <SegmentedControl label="Theme" options={THEME_OPTIONS} value={user.theme || 'day'} onChange={(value) => save('theme', value)} />
      </div>
      <div className={styles.setting}>
        <div>
          <h3 className={styles.settingLabel}>Profile visibility</h3>
          <p className={styles.text}>
            {user.profile_visibility === 'private'
              ? 'Only readers you approve can see your library, playlists, genre wheel and stats. Your reviews stay public.'
              : 'Anyone can see your library, playlists, genre wheel and stats.'}
          </p>
        </div>
        <SegmentedControl
          label="Profile visibility"
          options={VISIBILITY_OPTIONS}
          value={user.profile_visibility || 'public'}
          onChange={(value) => save('profile_visibility', value)}
        />
      </div>
    </fieldset>
  );
}

function PasswordForm() {
  const toast = useToast();
  const empty = { current: '', next: '', confirm: '' };
  const [values, setValues] = useState(empty);
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);

  const update = (field) => (event) => {
    setValues((v) => ({ ...v, [field]: event.target.value }));
    setErrors((e) => ({ ...e, [field]: undefined }));
  };

  const submit = async (event) => {
    event.preventDefault();
    const found = collectErrors({
      current: values.current ? null : 'Enter your current password.',
      next: validatePassword(values.next) || (values.next === values.current ? 'Choose a different password.' : null),
      confirm: values.confirm === values.next ? null : 'The passwords don’t match.',
    });
    setErrors(found);
    if (Object.keys(found).length) return;

    setBusy(true);
    try {
      await changePassword(values.current, values.next);
      setValues(empty);
      toast.success('Password changed.');
    } catch (err) {
      if (err.status === 403) setErrors({ current: 'This password is incorrect.' });
      else if (err.status === 400) setErrors({ next: err.message });
      else toast.error(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className={`${page.card} ${styles.form}`} onSubmit={submit} noValidate>
      <div>
        <h2 className={styles.title}>Password</h2>
        <p className={styles.text}>Use 8 to 72 characters.</p>
      </div>
      <Field label="Current password" type="password" value={values.current} onChange={update('current')} error={errors.current} autoComplete="current-password" />
      <div className={styles.row}>
        <Field label="New password" type="password" value={values.next} onChange={update('next')} error={errors.next} autoComplete="new-password" maxLength={72} />
        <Field label="Confirm new password" type="password" value={values.confirm} onChange={update('confirm')} error={errors.confirm} autoComplete="new-password" maxLength={72} />
      </div>
      <div className={styles.actions}>
        <Button type="submit" variant="primary" loading={busy}>
          Change password
        </Button>
      </div>
    </form>
  );
}
