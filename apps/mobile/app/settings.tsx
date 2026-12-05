import Ionicons from '@expo/vector-icons/Ionicons';
import { Link } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, ScrollView, StyleSheet, Switch, Text, TextInput, View } from 'react-native';

import { Screen } from '@/components/Screen';
import { useUsage } from '@/hooks/useAgent';
import { useNotificationSettings, useSaveNotificationSettings } from '@/hooks/useNotifications';
import { useSession } from '@/hooks/useSession';
import { languages, setLanguage } from '@/i18n';
import type { NotificationSettings } from '@/services/notifications';
import { signOut } from '@/services/auth';
import { useTheme } from '@/theme';

export default function SettingsScreen() {
  const { t, i18n } = useTranslation();
  const { colors, spacing, radius, typography } = useTheme();
  const session = useSession();
  const notifications = useNotificationSettings();
  const saveNotifications = useSaveNotificationSettings();

  // The server writes reports and push messages in this language too.
  const chooseLanguage = (code: 'en' | 'zh') => {
    void setLanguage(code);
    if (notifications.data && notifications.data.language !== code) {
      saveNotifications.mutate({ ...notifications.data, language: code });
    }
  };

  return (
    <Screen>
      <ScrollView>
        <Text
          accessibilityRole="header"
          style={[typography.caption, { color: colors.textSecondary, marginBottom: spacing.sm }]}
        >
          {t('settings.account')}
        </Text>
        <View
          style={{
            backgroundColor: colors.surface,
            borderRadius: radius.md,
            marginBottom: spacing.lg,
          }}
        >
          <View style={[styles.row, { padding: spacing.md }]}>
            <Text style={[typography.body, { color: colors.text }]}>{session?.username}</Text>
            <Pressable
              accessibilityRole="button"
              hitSlop={spacing.sm}
              onPress={() => void signOut()}
            >
              <Text style={[typography.body, { color: colors.negative }]}>
                {t('settings.signOut')}
              </Text>
            </Pressable>
          </View>
          <Link href="/account" asChild>
            <Pressable
              accessibilityRole="button"
              style={StyleSheet.flatten([
                styles.row,
                {
                  padding: spacing.md,
                  borderTopWidth: StyleSheet.hairlineWidth,
                  borderColor: colors.border,
                },
              ])}
            >
              <Text style={[typography.body, { color: colors.text }]}>{t('settings.manage')}</Text>
              <Ionicons name="chevron-forward" size={18} color={colors.textSecondary} />
            </Pressable>
          </Link>
        </View>
        <Text
          accessibilityRole="header"
          style={[typography.caption, { color: colors.textSecondary, marginBottom: spacing.sm }]}
        >
          {t('settings.language')}
        </Text>
        <View style={{ backgroundColor: colors.surface, borderRadius: radius.md }}>
          {languages.map(({ code, label }, index) => {
            const selected = i18n.language === code;
            return (
              <Pressable
                key={code}
                accessibilityLabel={label}
                accessibilityRole="radio"
                accessibilityState={{ checked: selected }}
                onPress={() => chooseLanguage(code)}
                style={[
                  styles.row,
                  { padding: spacing.md },
                  index > 0 && {
                    borderTopWidth: StyleSheet.hairlineWidth,
                    borderColor: colors.border,
                  },
                ]}
              >
                <Text style={[typography.body, { color: colors.text }]}>{label}</Text>
                {selected && <Ionicons name="checkmark" size={20} color={colors.accent} />}
              </Pressable>
            );
          })}
        </View>
        {notifications.data ? (
          <Notifications
            settings={notifications.data}
            onSave={(next) => saveNotifications.mutate(next)}
            failed={saveNotifications.isError}
          />
        ) : null}
        <Usage />
      </ScrollView>
    </Screen>
  );
}

const TIME = /^([01]\d|2[0-3]):[0-5]\d$/;
const TOGGLES = ['report', 'price', 'risk', 'earnings'] as const;

/** When the daily report arrives and which notifications are on. */
function Notifications({
  settings,
  onSave,
  failed,
}: {
  settings: NotificationSettings;
  onSave: (next: NotificationSettings) => void;
  failed: boolean;
}) {
  const { t } = useTranslation();
  const { colors, spacing, radius, typography } = useTheme();
  const [time, setTime] = useState<string | null>(null); // null: the saved value
  const [zone, setZone] = useState<string | null>(null);
  const [timeError, setTimeError] = useState(false);
  const shown = time ?? settings.daily_time.slice(0, 5);

  const commitTime = () => {
    if (time === null) return;
    if (!TIME.test(time)) return setTimeError(true);
    setTimeError(false);
    onSave({ ...settings, daily_time: time });
    setTime(null);
  };
  const commitZone = () => {
    if (zone === null || !zone.trim()) return setZone(null);
    onSave({ ...settings, timezone: zone.trim() });
    setZone(null);
  };
  const row = (index: number) => [
    styles.row,
    { padding: spacing.md },
    index > 0 && { borderTopWidth: StyleSheet.hairlineWidth, borderColor: colors.border },
  ];
  const input = [typography.body, styles.value, { color: colors.text }];

  return (
    <>
      <Text
        accessibilityRole="header"
        style={[
          typography.caption,
          { color: colors.textSecondary, marginTop: spacing.lg, marginBottom: spacing.sm },
        ]}
      >
        {t('notifications.settings.title')}
      </Text>
      <View style={{ backgroundColor: colors.surface, borderRadius: radius.md }}>
        {TOGGLES.map((key, index) => (
          <View key={key} style={row(index)}>
            <Text style={[typography.body, { color: colors.text }]}>
              {t(`notifications.settings.${key}`)}
            </Text>
            <Switch
              accessibilityLabel={t(`notifications.settings.${key}`)}
              value={settings[key]}
              onValueChange={(on) => onSave({ ...settings, [key]: on })}
            />
          </View>
        ))}
        <View style={row(1)}>
          <Text style={[typography.body, { color: colors.text }]}>
            {t('notifications.settings.time')}
          </Text>
          <TextInput
            accessibilityLabel={t('notifications.settings.time')}
            value={shown}
            onChangeText={setTime}
            onEndEditing={commitTime}
            onSubmitEditing={commitTime}
            maxLength={5}
            keyboardType="numbers-and-punctuation"
            style={input}
          />
        </View>
        <View style={row(1)}>
          <Text style={[typography.body, { color: colors.text }]}>
            {t('notifications.settings.timezone')}
          </Text>
          <TextInput
            accessibilityLabel={t('notifications.settings.timezone')}
            value={zone ?? settings.timezone}
            onChangeText={setZone}
            onEndEditing={commitZone}
            onSubmitEditing={commitZone}
            autoCapitalize="none"
            autoCorrect={false}
            style={input}
          />
        </View>
      </View>
      {timeError ? (
        <Text style={[typography.caption, { color: colors.negative, marginTop: spacing.xs }]}>
          {t('notifications.settings.invalidTime')}
        </Text>
      ) : null}
      {failed ? (
        <Text style={[typography.caption, { color: colors.negative, marginTop: spacing.xs }]}>
          {t('notifications.settings.invalidZone')}
        </Text>
      ) : null}
    </>
  );
}

/** What the assistant has used this month, so its cost is never a surprise. */
function Usage() {
  const { t, i18n } = useTranslation();
  const { colors, spacing, radius, typography } = useTheme();
  const usage = useUsage();
  const data = usage.data;
  if (!data) return null;
  const number = new Intl.NumberFormat(i18n.language);
  const tokens = data.month.input_tokens + data.month.output_tokens;
  const money = new Intl.NumberFormat(i18n.language, {
    style: 'currency',
    currency: 'USD',
    maximumFractionDigits: 4,
  });
  const rows: [string, string][] = [
    [t('agent.usage.model'), data.model ?? '—'],
    [t('agent.usage.answers'), number.format(data.month.answers)],
    [
      t('agent.usage.tokens'),
      data.monthly_token_budget === null
        ? number.format(tokens)
        : `${number.format(tokens)} ${t('agent.usage.budget', { budget: number.format(data.monthly_token_budget) })}`,
    ],
    [t('agent.usage.cost'), money.format(Number(data.month.cost))],
  ];
  return (
    <>
      <Text
        accessibilityRole="header"
        style={[
          typography.caption,
          { color: colors.textSecondary, marginTop: spacing.lg, marginBottom: spacing.sm },
        ]}
      >
        {t('agent.usage.title')}
      </Text>
      <View style={{ backgroundColor: colors.surface, borderRadius: radius.md }}>
        {rows.map(([label, value], index) => (
          <View
            key={label}
            style={[
              styles.row,
              { padding: spacing.md },
              index > 0 && { borderTopWidth: StyleSheet.hairlineWidth, borderColor: colors.border },
            ]}
          >
            <Text style={[typography.body, { color: colors.textSecondary }]}>{label}</Text>
            <Text style={[typography.body, { color: colors.text }]}>{value}</Text>
          </View>
        ))}
      </View>
    </>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  value: { textAlign: 'right', minWidth: 120 },
});
