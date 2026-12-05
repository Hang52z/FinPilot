import { useQuery } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { Screen } from '@/components/Screen';
import { errorKey } from '@/features/market/format';
import type { TranslationKey } from '@/i18n';
import { ApiError } from '@/services/api';
import { MIN_PASSWORD, registrationOpen, signIn, signUp, USERNAME } from '@/services/auth';
import { useTheme } from '@/theme';

const ERRORS: Record<string, TranslationKey> = {
  invalid_credentials: 'auth.invalidCredentials',
  too_many_attempts: 'auth.tooManyAttempts',
  auth_not_configured: 'auth.notConfigured',
  invalid_username: 'auth.invalidUsername',
  invalid_password: 'auth.invalidPassword',
  username_taken: 'auth.usernameTaken',
  registration_closed: 'auth.registrationClosed',
};

/** The rules the server applies to a new account, checked first to answer at once. */
function signUpProblem(username: string, password: string): TranslationKey | null {
  if (!USERNAME.test(username)) return 'auth.invalidUsername';
  if (password.length < MIN_PASSWORD || password.toLowerCase() === username.toLowerCase())
    return 'auth.invalidPassword';
  return null;
}

export default function LoginScreen() {
  const { t } = useTranslation();
  const { colors, radius, spacing, typography } = useTheme();
  const registration = useQuery({ queryKey: ['registration'], queryFn: registrationOpen });
  const [creating, setCreating] = useState(false);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  // Submit can fire in the same tick as the last keystroke, before a re-render: read the refs.
  const typed = useRef({ username: '', password: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<TranslationKey | null>(null);

  const submit = async () => {
    const name = typed.current.username.trim();
    const secret = typed.current.password;
    if (!name || !secret || busy) return;
    const problem = creating ? signUpProblem(name, secret) : null;
    setError(problem);
    if (problem) return;
    setBusy(true);
    try {
      await (creating ? signUp : signIn)(name, secret);
    } catch (e) {
      setError((e instanceof ApiError && ERRORS[e.code]) || errorKey(e));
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
  const action = creating ? t('auth.createAccount') : t('auth.signIn');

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
          autoComplete={creating ? 'new-password' : 'current-password'}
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
          textContentType={creating ? 'newPassword' : 'password'}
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
          accessibilityLabel={action}
          accessibilityState={{ disabled: busy, busy }}
          disabled={busy}
          onPress={() => void submit()}
          style={[styles.button, { backgroundColor: colors.accent, borderRadius: radius.md }]}
        >
          {busy ? (
            <ActivityIndicator color={colors.background} />
          ) : (
            <Text style={[typography.heading, { color: colors.background }]}>{action}</Text>
          )}
        </Pressable>
        {registration.data?.open ? (
          <Pressable
            accessibilityRole="button"
            hitSlop={spacing.sm}
            onPress={() => {
              setCreating(!creating);
              setError(null);
            }}
            style={styles.switch}
          >
            <Text style={[typography.body, { color: colors.accent }]}>
              {creating ? t('auth.haveAccount') : t('auth.createAccount')}
            </Text>
          </Pressable>
        ) : null}
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  form: { flex: 1, justifyContent: 'center', width: '100%', maxWidth: 360, alignSelf: 'center' },
  button: { alignItems: 'center', justifyContent: 'center', minHeight: 48 },
  switch: { alignSelf: 'center' },
});
