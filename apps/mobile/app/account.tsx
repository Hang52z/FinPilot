import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  ActivityIndicator,
  Platform,
  Pressable,
  ScrollView,
  Share,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';

import { Screen } from '@/components/Screen';
import { errorKey } from '@/features/market/format';
import type { TranslationKey } from '@/i18n';
import { ApiError } from '@/services/api';
import { changePassword, deleteAccount, exportData, MIN_PASSWORD } from '@/services/auth';
import { useTheme } from '@/theme';

/** Save the export: a file download on the web, the share sheet on a phone. */
async function save(data: Record<string, unknown>) {
  const text = JSON.stringify(data, null, 2);
  const name = `finpilot-${String(data.exported_at).slice(0, 10)}.json`;
  if (Platform.OS === 'web') {
    const url = URL.createObjectURL(new Blob([text], { type: 'application/json' }));
    const link = Object.assign(document.createElement('a'), { href: url, download: name });
    link.click();
    URL.revokeObjectURL(url);
  } else {
    await Share.share({ title: name, message: text });
  }
}

function problem(e: unknown): TranslationKey {
  if (e instanceof ApiError && e.code === 'invalid_credentials') return 'account.wrongPassword';
  if (e instanceof ApiError && e.code === 'invalid_password') return 'auth.invalidPassword';
  return errorKey(e);
}

export default function AccountScreen() {
  const { t } = useTranslation();
  const { colors, radius, spacing, typography } = useTheme();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [deletePassword, setDeletePassword] = useState('');
  const [busy, setBusy] = useState<'password' | 'export' | 'delete' | null>(null);
  const [result, setResult] = useState<{
    of: 'password' | 'export' | 'delete';
    text: TranslationKey;
    failed: boolean;
  } | null>(null);

  const run = async (
    of: 'password' | 'export' | 'delete',
    work: () => Promise<void>,
    done?: TranslationKey,
  ) => {
    if (busy) return;
    setBusy(of);
    setResult(null);
    try {
      await work();
      if (done) setResult({ of, text: done, failed: false });
    } catch (e) {
      setResult({ of, text: problem(e), failed: true });
    } finally {
      setBusy(null);
    }
  };

  const submitPassword = () => {
    if (!current || !next) return;
    if (next.length < MIN_PASSWORD) {
      setResult({ of: 'password', text: 'auth.invalidPassword', failed: true });
      return;
    }
    void run(
      'password',
      async () => {
        await changePassword(current, next);
        setCurrent('');
        setNext('');
      },
      'account.passwordChanged',
    );
  };

  const field = [
    typography.body,
    { color: colors.text, padding: spacing.md, borderColor: colors.border },
  ];
  const card = { backgroundColor: colors.surface, borderRadius: radius.md };
  const heading = [
    typography.caption,
    { color: colors.textSecondary, marginTop: spacing.lg, marginBottom: spacing.sm },
  ];
  const message = (of: 'password' | 'export' | 'delete') =>
    result?.of === of ? (
      <Text
        accessibilityLiveRegion="polite"
        accessibilityRole={result.failed ? 'alert' : undefined}
        style={[
          typography.caption,
          { color: result.failed ? colors.negative : colors.textSecondary, marginTop: spacing.xs },
        ]}
      >
        {t(result.text)}
      </Text>
    ) : null;
  const button = (
    of: 'password' | 'export' | 'delete',
    label: string,
    onPress: () => void,
    color = colors.accent,
  ) => (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: busy !== null, busy: busy === of }}
      disabled={busy !== null}
      onPress={onPress}
      style={[styles.row, { padding: spacing.md }]}
    >
      {busy === of ? (
        <ActivityIndicator color={color} />
      ) : (
        <Text style={[typography.body, { color }]}>{label}</Text>
      )}
    </Pressable>
  );
  const divider = { borderTopWidth: StyleSheet.hairlineWidth, borderColor: colors.border };

  return (
    <Screen>
      <ScrollView keyboardShouldPersistTaps="handled">
        <Text accessibilityRole="header" style={[heading, { marginTop: 0 }]}>
          {t('account.password')}
        </Text>
        <View style={card}>
          <TextInput
            accessibilityLabel={t('account.currentPassword')}
            autoCapitalize="none"
            autoComplete="current-password"
            onChangeText={setCurrent}
            placeholder={t('account.currentPassword')}
            placeholderTextColor={colors.textSecondary}
            secureTextEntry
            style={field}
            textContentType="password"
            value={current}
          />
          <TextInput
            accessibilityLabel={t('account.newPassword')}
            autoCapitalize="none"
            autoComplete="new-password"
            onChangeText={setNext}
            onSubmitEditing={submitPassword}
            placeholder={t('account.newPassword')}
            placeholderTextColor={colors.textSecondary}
            secureTextEntry
            style={[field, divider]}
            textContentType="newPassword"
            value={next}
          />
          <View style={divider}>
            {button('password', t('account.changePassword'), submitPassword)}
          </View>
        </View>
        {message('password')}

        <Text accessibilityRole="header" style={heading}>
          {t('account.data')}
        </Text>
        <View style={card}>
          {button(
            'export',
            t('account.export'),
            () => void run('export', async () => save(await exportData()), 'account.exported'),
          )}
        </View>
        {message('export')}

        <Text accessibilityRole="header" style={heading}>
          {t('account.delete')}
        </Text>
        <View style={card}>
          <TextInput
            accessibilityLabel={t('auth.password')}
            autoCapitalize="none"
            autoComplete="current-password"
            onChangeText={setDeletePassword}
            placeholder={t('auth.password')}
            placeholderTextColor={colors.textSecondary}
            secureTextEntry
            style={field}
            textContentType="password"
            value={deletePassword}
          />
          <View style={divider}>
            {button(
              'delete',
              t('account.delete'),
              () => {
                if (deletePassword) void run('delete', () => deleteAccount(deletePassword));
              },
              colors.negative,
            )}
          </View>
        </View>
        <Text style={[typography.caption, { color: colors.textSecondary, marginTop: spacing.xs }]}>
          {t('account.deleteNotice')}
        </Text>
        {message('delete')}
      </ScrollView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  row: { alignItems: 'center', justifyContent: 'center', minHeight: 48 },
});
