import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';

import { contentColumn, useLayout, useTheme } from '@/theme';

export function Screen({ children }: { children?: ReactNode }) {
  const { colors, spacing } = useTheme();
  const { wide } = useLayout();
  return (
    <View style={[styles.root, { backgroundColor: colors.background }]}>
      <View
        style={[
          styles.root,
          contentColumn,
          { padding: spacing.md, paddingTop: wide ? spacing.lg : spacing.md },
        ]}
      >
        {children}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({ root: { flex: 1 } });
