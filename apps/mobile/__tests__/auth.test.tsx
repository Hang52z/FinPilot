import AsyncStorage from '@react-native-async-storage/async-storage';
import { act, fireEvent } from '@testing-library/react-native';
import * as SecureStore from 'expo-secure-store';
import { renderRouter, screen } from 'expo-router/testing-library';

import i18n from '@/i18n';
import { endSession } from '@/services/session';
import { healthy, mockApi } from '@/test-utils/mockApi';

const settle = () => act(() => jest.advanceTimersByTimeAsync(100));

const home = {
  'GET /health': healthy,
  'GET /watchlist': { items: [], source: 'tiingo', fetched_at: null },
  'GET /auth/registration': { open: false },
};

const issued = (token: string, refresh: string | null = `refresh-${token}`) => ({
  username: 'hang',
  access_token: token,
  expires_at: '2026-12-31T00:00:00Z',
  refresh_token: refresh,
});

beforeEach(async () => {
  await i18n.changeLanguage('en');
});

async function fillIn(username: string, password: string, button = 'Sign in') {
  await fireEvent.changeText(screen.getByLabelText('Username'), username);
  await fireEvent.changeText(screen.getByLabelText('Password'), password);
  await fireEvent.press(screen.getByRole('button', { name: button }));
  await settle();
}

function sentHeaders(path: string) {
  return (global.fetch as jest.Mock).mock.calls
    .filter(([url]) => String(url).endsWith(path))
    .map(([, init]) => init.headers.Authorization);
}

it('asks to sign in, then opens the app and keeps the session', async () => {
  await endSession();
  const calls = mockApi({
    ...home,
    'POST /auth/login': ({ body }) =>
      (body as { password: string }).password === 'right'
        ? { body: issued('signed-token') }
        : { status: 401, body: { error: 'invalid_credentials' } },
  });
  await renderRouter('./app', { initialUrl: '/' });

  expect(await screen.findByRole('button', { name: 'Sign in' })).toBeOnTheScreen();
  expect(calls).not.toContain('GET /watchlist'); // nothing is asked before signing in
  expect(screen.queryByRole('button', { name: 'Create account' })).toBeNull(); // sign-up closed

  await fillIn('hang', 'wrong');
  expect(screen.getByText('Incorrect username or password')).toBeOnTheScreen();

  await fillIn('hang', 'right');
  expect(await screen.findByText('No symbols')).toBeOnTheScreen();
  const login = (global.fetch as jest.Mock).mock.calls.find(([url]) =>
    String(url).endsWith('/auth/login'),
  );
  expect(JSON.parse(login[1].body)).toMatchObject({ client: 'app' });
  expect(sentHeaders('/watchlist')).toContain('Bearer signed-token');
  // The refresh token is in the keychain; only the username is in plain storage.
  expect(await SecureStore.getItemAsync('finpilot.refresh')).toBe('refresh-signed-token');
  expect(await AsyncStorage.getItem('finpilot.user')).toBe('hang');
});

it('renews an expired access token once and repeats the request', async () => {
  let refreshed = false;
  const calls = mockApi({
    ...home,
    'GET /watchlist': () =>
      refreshed
        ? { body: { items: [], source: 'tiingo', fetched_at: null } }
        : { status: 401, body: { error: 'unauthorized' } },
    'POST /auth/refresh': ({ body }) => {
      expect(body).toEqual({ refresh_token: 'test-refresh' });
      refreshed = true;
      return { body: issued('renewed-token') };
    },
  });
  await renderRouter('./app', { initialUrl: '/' });

  expect(await screen.findByText('No symbols')).toBeOnTheScreen();
  expect(calls.filter((c) => c === 'POST /auth/refresh')).toHaveLength(1);
  expect(sentHeaders('/watchlist')).toEqual(['Bearer test-token', 'Bearer renewed-token']);
  expect(await SecureStore.getItemAsync('finpilot.refresh')).toBe('refresh-renewed-token');
});

it('signs out when the session cannot be renewed', async () => {
  mockApi({
    ...home,
    'GET /watchlist': () => ({ status: 401, body: { error: 'unauthorized' } }),
    'POST /auth/refresh': () => ({ status: 401, body: { error: 'unauthorized' } }),
  });
  await renderRouter('./app', { initialUrl: '/' });

  expect(await screen.findByRole('button', { name: 'Sign in' })).toBeOnTheScreen();
  expect(await SecureStore.getItemAsync('finpilot.refresh')).toBeNull();
  expect(await AsyncStorage.getItem('finpilot.user')).toBeNull();
});

it('signs out from settings, ending the session on the server', async () => {
  const calls = mockApi({ ...home, 'POST /auth/logout': { status: 204 } });
  await renderRouter('./app', { initialUrl: '/' });
  await screen.findByText('No symbols');
  await fireEvent.press(screen.getAllByLabelText('Settings')[0]);

  expect(await screen.findByText('hang')).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole('button', { name: 'Sign out' }));
  await settle();

  expect(calls).toContain('POST /auth/logout');
  expect(screen.getByRole('button', { name: 'Sign in' })).toBeOnTheScreen();
});

it('explains too many attempts', async () => {
  await endSession();
  mockApi({
    ...home,
    'POST /auth/login': () => ({ status: 429, body: { error: 'too_many_attempts' } }),
  });
  await renderRouter('./app', { initialUrl: '/' });
  await screen.findByRole('button', { name: 'Sign in' });

  await fillIn('hang', 'x');

  expect(screen.getByText('Too many attempts. Try again later.')).toBeOnTheScreen();
});

it('creates an account when sign-up is open', async () => {
  await endSession();
  const calls = mockApi({
    ...home,
    'GET /auth/registration': { open: true },
    'POST /auth/register': ({ body }) =>
      (body as { username: string }).username === 'taken'
        ? { status: 409, body: { error: 'username_taken' } }
        : { status: 201, body: { ...issued('new-token'), username: 'newbie' } },
  });
  await renderRouter('./app', { initialUrl: '/' });
  await fireEvent.press(await screen.findByRole('button', { name: 'Create account' }));

  await fillIn('newbie', 'short', 'Create account');
  expect(
    screen.getByText('Passwords have at least 10 characters and differ from the username'),
  ).toBeOnTheScreen();
  expect(calls).not.toContain('POST /auth/register'); // checked before sending

  await fillIn('taken', 'long enough pass', 'Create account');
  expect(screen.getByText('That username is taken')).toBeOnTheScreen();

  await fillIn('newbie', 'long enough pass', 'Create account');
  expect(await screen.findByText('No symbols')).toBeOnTheScreen();
});

it('changes the password, exports data and deletes the account', async () => {
  const calls = mockApi({
    ...home,
    'POST /auth/password': ({ body }) =>
      (body as { current_password: string }).current_password === 'old password!'
        ? { status: 204 }
        : { status: 401, body: { error: 'invalid_credentials' } },
    'GET /account/export': { exported_at: '2026-12-06T00:00:00Z', watchlist: [] },
    'DELETE /account': ({ body }) =>
      (body as { password: string }).password === 'old password!'
        ? { status: 204 }
        : { status: 401, body: { error: 'invalid_credentials' } },
  });
  await renderRouter('./app', { initialUrl: '/account' });
  const change = await screen.findByRole('button', { name: 'Change password' });

  await fireEvent.changeText(screen.getByLabelText('Current password'), 'wrong one');
  await fireEvent.changeText(screen.getByLabelText('New password'), 'a new long password');
  await fireEvent.press(change);
  await settle();
  expect(screen.getByText('Incorrect password')).toBeOnTheScreen();

  await fireEvent.changeText(screen.getByLabelText('Current password'), 'old password!');
  await fireEvent.press(change);
  await settle();
  expect(screen.getByText('Password changed. Other devices are signed out.')).toBeOnTheScreen();

  await fireEvent.press(screen.getByRole('button', { name: 'Export data' }));
  await settle();
  expect(calls).toContain('GET /account/export');

  await fireEvent.changeText(screen.getByLabelText('Password'), 'old password!');
  await fireEvent.press(screen.getByRole('button', { name: 'Delete account' }));
  await settle();
  expect(calls).toContain('DELETE /account');
  expect(await screen.findByRole('button', { name: 'Sign in' })).toBeOnTheScreen();
  expect(await SecureStore.getItemAsync('finpilot.refresh')).toBeNull();
});
