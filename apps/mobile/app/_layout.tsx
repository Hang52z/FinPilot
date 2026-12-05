import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { DarkTheme, DefaultTheme, Stack, ThemeProvider } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { useSession } from '@/hooks/useSession';
import { restoreLanguage } from '@/i18n'; // also initializes i18next
import { ApiError } from '@/services/api';
import { loadSession } from '@/services/session';
import { useTheme } from '@/theme';

/** Retry once for network and server errors; a 4xx answer will not change on retry. */
function retry(failures: number, error: Error) {
  const clientError = error instanceof ApiError && error.status >= 400 && error.status < 500;
  return !clientError && failures < 1;
}

// Deep links to a modal (e.g. /settings) open with the tabs underneath.
export const unstable_settings = { anchor: '(tabs)' };

export default function RootLayout() {
  const [queryClient] = useState(() => new QueryClient({ defaultOptions: { queries: { retry } } }));
  const { t } = useTranslation();
  const { scheme, colors } = useTheme();
  const base = scheme === 'dark' ? DarkTheme : DefaultTheme;

  const session = useSession();
  const signedIn = Boolean(session);

  useEffect(() => {
    void restoreLanguage();
    void loadSession();
  }, []);

  // Signing out drops every cached response, so nothing shows before the next sign-in.
  useEffect(() => {
    if (session === null) queryClient.clear();
  }, [session, queryClient]);

  if (session === undefined) return null; // reading the saved session

  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider
        value={{
          ...base,
          colors: {
            ...base.colors,
            primary: colors.accent,
            background: colors.background,
            card: colors.background,
            text: colors.text,
            border: colors.border,
          },
        }}
      >
        <StatusBar style="auto" />
        <Stack>
          <Stack.Protected guard={signedIn}>
            <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
            <Stack.Screen name="stock/[symbol]" options={{ headerShadowVisible: false }} />
            <Stack.Screen
              name="settings"
              options={{ title: t('settings.title'), presentation: 'modal' }}
            />
            <Stack.Screen
              name="account"
              options={{ title: t('account.title'), presentation: 'modal' }}
            />
            <Stack.Screen name="transaction" options={{ presentation: 'modal' }} />
            <Stack.Screen
              name="conversations"
              options={{ title: t('agent.history'), presentation: 'modal' }}
            />
            <Stack.Screen
              name="notifications"
              options={{ title: t('notifications.title'), presentation: 'modal' }}
            />
            <Stack.Screen
              name="alerts"
              options={{ title: t('alerts.title'), presentation: 'modal' }}
            />
            <Stack.Screen name="report/[date]" options={{ headerShadowVisible: false }} />
          </Stack.Protected>
          <Stack.Protected guard={!signedIn}>
            <Stack.Screen name="login" options={{ headerShown: false }} />
          </Stack.Protected>
        </Stack>
      </ThemeProvider>
    </QueryClientProvider>
  );
}
