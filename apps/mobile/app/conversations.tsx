import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { ErrorRow } from '@/components/ErrorRow';
import { Screen } from '@/components/Screen';
import { errorKey } from '@/features/market/format';
import { useConversations, useDeleteConversation } from '@/hooks/useAgent';
import { useTheme } from '@/theme';

export default function ConversationsScreen() {
  const { t, i18n } = useTranslation();
  const { colors, spacing, radius, typography } = useTheme();
  const list = useConversations();
  const remove = useDeleteConversation();
  const [confirming, setConfirming] = useState<number | null>(null);
  const date = new Intl.DateTimeFormat(i18n.language, { dateStyle: 'medium' });
  const items = list.data?.conversations ?? [];

  return (
    <Screen>
      {list.isError ? (
        <ErrorRow message={t(errorKey(list.error))} onRetry={() => void list.refetch()} />
      ) : null}
      {list.isPending ? <ActivityIndicator /> : null}
      {list.isSuccess && items.length === 0 ? (
        <Text style={[typography.body, { color: colors.textSecondary }]}>{t('agent.empty')}</Text>
      ) : null}
      {remove.isError ? <ErrorRow message={t(errorKey(remove.error))} /> : null}
      <ScrollView>
        <View style={{ backgroundColor: colors.surface, borderRadius: radius.md }}>
          {items.map((c, index) => (
            <View
              key={c.id}
              style={[
                styles.row,
                { padding: spacing.md, gap: spacing.md },
                index > 0 && {
                  borderTopWidth: StyleSheet.hairlineWidth,
                  borderColor: colors.border,
                },
              ]}
            >
              <Pressable
                accessibilityRole="button"
                onPress={() => router.dismissTo({ pathname: '/ai', params: { c: String(c.id) } })}
                style={styles.grow}
              >
                <Text numberOfLines={1} style={[typography.body, { color: colors.text }]}>
                  {c.title}
                </Text>
                <Text style={[typography.caption, { color: colors.textSecondary }]}>
                  {date.format(new Date(c.updated_at))}
                </Text>
              </Pressable>
              {confirming === c.id ? (
                <Pressable
                  accessibilityRole="button"
                  disabled={remove.isPending}
                  hitSlop={spacing.sm}
                  onPress={() => remove.mutate(c.id, { onSettled: () => setConfirming(null) })}
                >
                  <Text style={[typography.body, { color: colors.negative }]}>
                    {t('agent.confirmDelete')}
                  </Text>
                </Pressable>
              ) : (
                <Pressable
                  accessibilityLabel={t('agent.delete')}
                  accessibilityRole="button"
                  hitSlop={spacing.sm}
                  onPress={() => setConfirming(c.id)}
                >
                  <Ionicons name="trash-outline" size={20} color={colors.textSecondary} />
                </Pressable>
              )}
            </View>
          ))}
        </View>
      </ScrollView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center' },
  grow: { flex: 1 },
});
