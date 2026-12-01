import { StyleSheet, Text, View } from 'react-native';

import { useTheme } from '@/theme';

export type Row = { label: string; cells: (string | null)[] };

type Props = {
  /** Column titles; the first one heads the row labels. */
  columns: string[];
  rows: Row[];
  /** [row, column] of the cell to emphasise, e.g. the base case. */
  highlight?: [number, number];
};

/** Small numeric table. `null` cells show a dash. */
export function DataTable({ columns, rows, highlight }: Props) {
  const { colors, spacing, typography } = useTheme();
  const cell = (text: string | null, strong: boolean, secondary: boolean, key: number) => (
    <Text
      key={key}
      style={[
        typography.caption,
        styles.cell,
        styles.numbers,
        { color: secondary ? colors.textSecondary : colors.text },
        strong && styles.strong,
      ]}
    >
      {text ?? '—'}
    </Text>
  );
  const line = { paddingVertical: spacing.sm, borderColor: colors.border };

  return (
    <View>
      <View style={[styles.row, line]}>
        <Text style={[typography.caption, styles.label, { color: colors.textSecondary }]}>
          {columns[0]}
        </Text>
        {columns.slice(1).map((c, i) => cell(c, false, true, i))}
      </View>
      {rows.map((row, r) => (
        <View key={row.label} style={[styles.row, line]}>
          <Text style={[typography.caption, styles.label, { color: colors.textSecondary }]}>
            {row.label}
          </Text>
          {row.cells.map((c, i) => cell(c, highlight?.[0] === r && highlight?.[1] === i, false, i))}
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    borderBottomWidth: StyleSheet.hairlineWidth,
  },
  label: { flex: 1.3 },
  cell: { flex: 1, textAlign: 'right' },
  numbers: { fontVariant: ['tabular-nums'] },
  strong: { fontWeight: '700' },
});
