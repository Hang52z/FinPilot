// Rendering the full router is slow on the first test of a file.
jest.setTimeout(30_000);

jest.mock('@react-native-async-storage/async-storage', () =>
  require('@react-native-async-storage/async-storage/jest/async-storage-mock'),
);

// Tests start signed in; auth.test.tsx covers signing in and out.
beforeEach(async () => {
  const { setSession } = require('@/services/session');
  await setSession({ username: 'hang', token: 'test-token' });
});
