import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import type { ReactNode } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { contentColumn, useTheme } from '@/theme';

type Props = { title: string; backLabel?: string; right?: ReactNode };

/**
 * Header for wide windows: title and actions line up with the centered content column
 * instead of sitting at the far edges of the window.
 */
export function PageHeader({ title, backLabel, right }: Props) {
  const { colors, spacing, typography } = useTheme();
  const back = () => (router.canGoBack() ? router.back() : router.navigate('/'));

  return (
    <View style={{ backgroundColor: colors.background }}>
      <View
        style={[
          contentColumn,
          styles.row,
          { paddingHorizontal: spacing.md, paddingTop: spacing.lg, gap: spacing.sm },
        ]}
      >
        {backLabel ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={backLabel}
            hitSlop={spacing.sm}
            onPress={back}
          >
            <Ionicons name="chevron-back" size={22} color={colors.text} />
          </Pressable>
        ) : null}
        <Text
          accessibilityRole="header"
          numberOfLines={1}
          style={[typography.title, styles.title, { color: colors.text }]}
        >
          {title}
        </Text>
        {right}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center' },
  title: { flex: 1 },
});
