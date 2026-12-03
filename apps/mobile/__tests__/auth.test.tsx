import AsyncStorage from '@react-native-async-storage/async-storage';
import { act, fireEvent } from '@testing-library/react-native';
import { renderRouter, screen } from 'expo-router/testing-library';

import i18n from '@/i18n';
import { setSession } from '@/services/session';
import { healthy, mockApi } from '@/test-utils/mockApi';

const settle = () => act(() => jest.advanceTimersByTimeAsync(100));

const home = {
  'GET /health': healthy,
  'GET /watchlist': { items: [], source: 'tiingo', fetched_at: null },
};

beforeEach(async () => {
  await i18n.changeLanguage('en');
});

async function signedOut() {
  await setSession(null);
}

async function signInWith(username: string, password: string) {
  await fireEvent.changeText(screen.getByLabelText('Username'), username);
  await fireEvent.changeText(screen.getByLabelText('Password'), password);
  await fireEvent.press(screen.getByRole('button', { name: 'Sign in' }));
  await settle();
}

it('asks to sign in, then opens the app and remembers the session', async () => {
  await signedOut();
  const calls = mockApi({
    ...home,
    'POST /auth/login': ({ body }) =>
      (body as { password: string }).password === 'right'
        ? {
            body: {
              username: 'hang',
              token: 'signed-token',
              expires_at: '2026-12-31T00:00:00Z',
            },
          }
        : { status: 401, body: { error: 'invalid_credentials' } },
  });
  await renderRouter('./app', { initialUrl: '/' });

  expect(await screen.findByRole('button', { name: 'Sign in' })).toBeOnTheScreen();
  expect(calls).not.toContain('GET /watchlist'); // nothing is asked before signing in

  await signInWith('hang', 'wrong');
  expect(screen.getByText('Incorrect username or password')).toBeOnTheScreen();

  await signInWith('hang', 'right');
  expect(await screen.findByText('No symbols')).toBeOnTheScreen();
  expect(JSON.parse((await AsyncStorage.getItem('finpilot.session')) ?? 'null')).toEqual({
    username: 'hang',
    token: 'signed-token',
  });
});

it('sends the token with every request', async () => {
  mockApi(home);
  await renderRouter('./app', { initialUrl: '/' });
  await screen.findByText('No symbols');

  const watchlist = (global.fetch as jest.Mock).mock.calls.find(([url]) =>
    String(url).endsWith('/watchlist'),
  );
  expect(watchlist?.[1].headers).toMatchObject({ Authorization: 'Bearer test-token' });
});

it('signs out when the server no longer accepts the token', async () => {
  mockApi({
    ...home,
    'GET /watchlist': () => ({ status: 401, body: { error: 'unauthorized' } }),
  });
  await renderRouter('./app', { initialUrl: '/' });

  expect(await screen.findByRole('button', { name: 'Sign in' })).toBeOnTheScreen();
  expect(await AsyncStorage.getItem('finpilot.session')).toBeNull();
});

it('signs out from settings', async () => {
  mockApi(home);
  await renderRouter('./app', { initialUrl: '/' });
  await screen.findByText('No symbols');
  await fireEvent.press(screen.getAllByLabelText('Settings')[0]);

  expect(await screen.findByText('hang')).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole('button', { name: 'Sign out' }));
  await settle();

  expect(screen.getByRole('button', { name: 'Sign in' })).toBeOnTheScreen();
});

it('explains too many attempts', async () => {
  await signedOut();
  mockApi({
    ...home,
    'POST /auth/login': () => ({ status: 429, body: { error: 'too_many_attempts' } }),
  });
  await renderRouter('./app', { initialUrl: '/' });
  await screen.findByRole('button', { name: 'Sign in' });

  await signInWith('hang', 'x');

  expect(screen.getByText('Too many attempts. Try again in 15 minutes.')).toBeOnTheScreen();
});
