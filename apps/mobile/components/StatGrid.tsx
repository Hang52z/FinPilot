import { StyleSheet, Text, View } from 'react-native';

import { useTheme } from '@/theme';

/** Label and formatted value; `null` shows a dash, never zero. */
export type Stat = { label: string; value: string | null };

/** Two-column list of label/value rows. Consecutive stats share a row. */
export function StatGrid({ stats }: { stats: Stat[] }) {
  const { colors, spacing, typography } = useTheme();
  return (
    <View style={styles.grid}>
      {stats.map(({ label, value }) => (
        <View
          key={label}
          style={[
            styles.cell,
            { paddingVertical: spacing.sm + 2, borderColor: colors.border, gap: spacing.sm },
          ]}
        >
          <Text style={[typography.caption, styles.label, { color: colors.textSecondary }]}>
            {label}
          </Text>
          <Text style={[typography.caption, styles.numbers, { color: colors.text }]}>
            {value ?? '—'}
          </Text>
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  grid: { flexDirection: 'row', flexWrap: 'wrap', columnGap: 24 },
  cell: {
    flexBasis: '45%',
    flexGrow: 1,
    flexDirection: 'row',
    justifyContent: 'space-between',
    borderBottomWidth: StyleSheet.hairlineWidth,
  },
  label: { flexShrink: 1 },
  numbers: { fontVariant: ['tabular-nums'] },
});
