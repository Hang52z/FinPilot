import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { Screen } from '@/components/Screen';
import { errorKey } from '@/features/market/format';
import type { TranslationKey } from '@/i18n';
import { ApiError } from '@/services/api';
import { signIn } from '@/services/auth';
import { setSession } from '@/services/session';
import { useTheme } from '@/theme';

const SIGN_IN_ERRORS: Record<string, TranslationKey> = {
  invalid_credentials: 'auth.invalidCredentials',
  too_many_attempts: 'auth.tooManyAttempts',
  auth_not_configured: 'auth.notConfigured',
};

export default function LoginScreen() {
  const { t } = useTranslation();
  const { colors, radius, spacing, typography } = useTheme();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  // Submit can fire in the same tick as the last keystroke, before a re-render: read the refs.
  const typed = useRef({ username: '', password: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<TranslationKey | null>(null);

  const submit = async () => {
    const { username: name, password: secret } = typed.current;
    if (!name.trim() || !secret || busy) return;
    setBusy(true);
    setError(null);
    try {
      const session = await signIn(name.trim(), secret);
      await setSession({ username: session.username, token: session.token });
    } catch (e) {
      setError((e instanceof ApiError && SIGN_IN_ERRORS[e.code]) || errorKey(e));
      setBusy(false);
    }
  };

  const input = [
    typography.body,
    {
      backgroundColor: colors.surface,
      borderRadius: radius.md,
      color: colors.text,
      padding: spacing.md,
    },
  ];

  return (
    <Screen>
      <View style={[styles.form, { gap: spacing.md }]}>
        <Text accessibilityRole="header" style={[typography.title, { color: colors.text }]}>
          {t('auth.appName')}
        </Text>
        <TextInput
          accessibilityLabel={t('auth.username')}
          autoCapitalize="none"
          autoComplete="username"
          autoCorrect={false}
          onChangeText={(v) => {
            typed.current.username = v;
            setUsername(v);
          }}
          placeholder={t('auth.username')}
          placeholderTextColor={colors.textSecondary}
          returnKeyType="next"
          style={input}
          textContentType="username"
          value={username}
        />
        <TextInput
          accessibilityLabel={t('auth.password')}
          autoCapitalize="none"
          autoComplete="current-password"
          onChangeText={(v) => {
            typed.current.password = v;
            setPassword(v);
          }}
          onSubmitEditing={() => void submit()}
          placeholder={t('auth.password')}
          placeholderTextColor={colors.textSecondary}
          returnKeyType="go"
          secureTextEntry
          style={input}
          textContentType="password"
          value={password}
        />
        {error ? (
          <Text
            accessibilityLiveRegion="polite"
            accessibilityRole="alert"
            style={[typography.body, { color: colors.negative }]}
          >
            {t(error)}
          </Text>
        ) : null}
        <Pressable
          accessibilityRole="button"
          accessibilityState={{ disabled: busy, busy }}
          disabled={busy}
          onPress={() => void submit()}
          style={[styles.button, { backgroundColor: colors.accent, borderRadius: radius.md }]}
        >
          {busy ? (
            <ActivityIndicator color={colors.background} />
          ) : (
            <Text style={[typography.heading, { color: colors.background }]}>
              {t('auth.signIn')}
            </Text>
          )}
        </Pressable>
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  form: { flex: 1, justifyContent: 'center', width: '100%', maxWidth: 360, alignSelf: 'center' },
  button: { alignItems: 'center', justifyContent: 'center', minHeight: 48 },
});
