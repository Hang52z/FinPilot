import { Platform, ScrollView, StyleSheet, Text, View } from 'react-native';

import { parseMarkdown, type Inline } from '@/features/agent/markdown';
import { useTheme } from '@/theme';

function Spans({ parts }: { parts: Inline[] }) {
  const { colors } = useTheme();
  return (
    <>
      {parts.map((p, i) => (
        <Text
          key={i}
          style={[
            p.bold && styles.bold,
            p.code && [styles.code, { backgroundColor: colors.surface }],
          ]}
        >
          {p.text}
        </Text>
      ))}
    </>
  );
}

/** An answer's Markdown as native text: selectable, and read by screen readers in order. */
export function Markdown({ text }: { text: string }) {
  const { colors, spacing, radius, typography } = useTheme();
  const body = [typography.body, { color: colors.text }];

  return (
    <View style={{ gap: spacing.sm }}>
      {parseMarkdown(text).map((block, i) => {
        switch (block.type) {
          case 'heading':
            return (
              <Text key={i} accessibilityRole="header" style={[typography.heading, body[1]]}>
                <Spans parts={block.text} />
              </Text>
            );
          case 'paragraph':
            return (
              <Text key={i} selectable style={body}>
                <Spans parts={block.text} />
              </Text>
            );
          case 'list':
            return (
              <View key={i} style={{ gap: spacing.xs }}>
                {block.items.map((item, j) => (
                  <View key={j} style={styles.item}>
                    <Text style={[body, styles.marker, { color: colors.textSecondary }]}>
                      {block.ordered ? `${j + 1}.` : '•'}
                    </Text>
                    <Text selectable style={[body, styles.itemText]}>
                      <Spans parts={item} />
                    </Text>
                  </View>
                ))}
              </View>
            );
          case 'table':
            return (
              <ScrollView key={i} horizontal showsHorizontalScrollIndicator={false}>
                <View
                  style={{
                    borderColor: colors.border,
                    borderWidth: StyleSheet.hairlineWidth,
                    borderRadius: radius.sm,
                  }}
                >
                  {[block.header, ...block.rows].map((row, r) => (
                    <View
                      key={r}
                      style={[
                        styles.row,
                        r > 0 && { borderTopWidth: StyleSheet.hairlineWidth },
                        { borderColor: colors.border },
                        r === 0 && { backgroundColor: colors.surface },
                      ]}
                    >
                      {row.map((cell, c) => (
                        <Text
                          key={c}
                          selectable
                          style={[
                            typography.caption,
                            styles.cell,
                            { color: colors.text, padding: spacing.sm },
                            r === 0 && styles.bold,
                          ]}
                        >
                          <Spans parts={cell} />
                        </Text>
                      ))}
                    </View>
                  ))}
                </View>
              </ScrollView>
            );
        }
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  bold: { fontWeight: '600' },
  code: {
    fontFamily: Platform.select({ ios: 'Menlo', android: 'monospace', default: 'monospace' }),
  },
  item: { flexDirection: 'row', gap: 8 },
  marker: { minWidth: 18 },
  itemText: { flex: 1 },
  row: { flexDirection: 'row' },
  cell: { width: 120, fontVariant: ['tabular-nums'] },
});
