// Rendering the full router is slow on the first test of a file.
jest.setTimeout(30_000);

// Streaming requests use expo/fetch; in tests they go through the same mocked global fetch.
jest.mock('expo/fetch', () => ({
  fetch: (...args: unknown[]) => (global.fetch as (...a: unknown[]) => unknown)(...args),
}));

jest.mock('@react-native-async-storage/async-storage', () =>
  require('@react-native-async-storage/async-storage/jest/async-storage-mock'),
);

// The device keychain, in memory.
jest.mock('expo-secure-store', () => {
  const store = new Map<string, string>();
  return {
    getItemAsync: async (key: string) => store.get(key) ?? null,
    setItemAsync: async (key: string, value: string) => void store.set(key, value),
    deleteItemAsync: async (key: string) => void store.delete(key),
  };
});

// Tests start signed in; auth.test.tsx covers signing in and out.
beforeEach(async () => {
  const { startSession } = require('@/services/session');
  await startSession({
    username: 'hang',
    access_token: 'test-token',
    expires_at: '2026-12-31T00:00:00Z',
    refresh_token: 'test-refresh',
  });
});
