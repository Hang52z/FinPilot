import { Link, Stack, router, type Href } from 'expo-router';
import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { ErrorRow } from '@/components/ErrorRow';
import { Screen } from '@/components/Screen';
import { errorKey } from '@/features/market/format';
import { notificationText } from '@/features/notifications/format';
import { useInbox, useMarkRead } from '@/hooks/useNotifications';
import { useTheme } from '@/theme';

export default function NotificationsScreen() {
  const { t, i18n } = useTranslation();
  const { colors, spacing, radius, typography } = useTheme();
  const inbox = useInbox();
  const markRead = useMarkRead();
  const unread = inbox.data?.unread ?? 0;
  const items = inbox.data?.notifications ?? [];
  const time = new Intl.DateTimeFormat(i18n.language, { dateStyle: 'medium', timeStyle: 'short' });

  // Opening the inbox reads everything in it.
  const { mutate } = markRead;
  useEffect(() => {
    if (unread > 0) mutate();
  }, [unread, mutate]);

  return (
    <Screen>
      <Stack.Screen
        options={{
          headerRight: () => (
            <Link href="/alerts" asChild>
              <Pressable
                accessibilityRole="link"
                hitSlop={spacing.sm}
                style={{ marginHorizontal: spacing.md }}
              >
                <Text style={[typography.body, { color: colors.accent }]}>{t('alerts.title')}</Text>
              </Pressable>
            </Link>
          ),
        }}
      />
      {inbox.isError ? (
        <ErrorRow message={t(errorKey(inbox.error))} onRetry={() => void inbox.refetch()} />
      ) : null}
      {inbox.isPending ? <ActivityIndicator /> : null}
      {inbox.isSuccess && items.length === 0 ? (
        <Text style={[typography.body, { color: colors.textSecondary }]}>
          {t('notifications.empty')}
        </Text>
      ) : null}
      <ScrollView>
        <View style={{ backgroundColor: colors.surface, borderRadius: radius.md }}>
          {items.map((n, index) => {
            const { title, body } = notificationText(n.payload, t, i18n.language);
            return (
              <Pressable
                key={n.id}
                accessibilityRole="link"
                onPress={() => router.replace(n.url as Href)}
                style={[
                  { padding: spacing.md, gap: spacing.xs },
                  index > 0 && {
                    borderTopWidth: StyleSheet.hairlineWidth,
                    borderColor: colors.border,
                  },
                ]}
              >
                <Text style={[typography.body, { color: colors.text }, !n.read && styles.unread]}>
                  {title}
                </Text>
                <Text style={[typography.caption, { color: colors.textSecondary }]}>
                  {body} · {time.format(new Date(n.created_at))}
                </Text>
              </Pressable>
            );
          })}
        </View>
      </ScrollView>
    </Screen>
  );
}

const styles = StyleSheet.create({ unread: { fontWeight: '600' } });
