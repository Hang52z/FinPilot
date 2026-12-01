import { useState } from 'react';
import { type AccessibilityActionEvent, Platform, StyleSheet, Text, View } from 'react-native';
import Svg, { Line, Rect } from 'react-native-svg';

import { barGeometry } from '@/features/fundamentals/bars';
import { useTheme } from '@/theme';

export type BarPoint = { label: string; value: number | null };

type Props = {
  points: BarPoint[];
  /** Accessible name of the chart, e.g. "Revenue". */
  label: string;
  /** Text for one bar, e.g. "FY2026 · $215.94B". */
  describe: (point: BarPoint) => string;
};

const HEIGHT = 140;
const GAP = 6;

/**
 * Bar chart over periods. Shows the latest bar's value; hover, touch or the screen reader's
 * adjust actions show any other. Missing values leave an empty slot.
 */
export function BarChart({ points, label, describe }: Props) {
  const { colors, typography, spacing } = useTheme();
  const [width, setWidth] = useState(0);
  const [active, setActive] = useState<number | null>(null);
  const chart = barGeometry(
    points.map((p) => p.value),
    { width, height: HEIGHT, gap: GAP },
  );
  const shown = active ?? points.length - 1;
  const point = points[shown];

  const step = (e: AccessibilityActionEvent) => {
    const delta = e.nativeEvent.actionName === 'increment' ? 1 : -1;
    setActive(Math.min(points.length - 1, Math.max(0, shown + delta)));
  };

  return (
    <View style={{ gap: spacing.xs }}>
      <Text style={[typography.caption, styles.numbers, { color: colors.text }]}>
        {point ? describe(point) : ' '}
      </Text>
      <View style={{ height: HEIGHT }} onLayout={(e) => setWidth(e.nativeEvent.layout.width)}>
        {width > 0 ? (
          <Svg width={width} height={HEIGHT}>
            {chart.bars.map((bar, i) => {
              if (!bar) return null;
              const negative = (points[i].value ?? 0) < 0;
              const fill = negative
                ? colors.negative
                : i === shown
                  ? colors.text
                  : colors.textSecondary;
              return <Rect key={i} {...bar} fill={fill} rx={2} />;
            })}
            <Line
              x1={0}
              x2={width}
              y1={chart.baseline}
              y2={chart.baseline}
              stroke={colors.border}
              strokeWidth={1}
            />
          </Svg>
        ) : null}
        <View
          testID="bar-chart"
          accessible
          accessibilityRole="adjustable"
          accessibilityLabel={label}
          accessibilityValue={point ? { text: describe(point) } : undefined}
          accessibilityActions={[{ name: 'increment' }, { name: 'decrement' }]}
          onAccessibilityAction={step}
          onStartShouldSetResponder={() => true}
          onResponderGrant={(e) => setActive(chart.indexAt(e.nativeEvent.locationX))}
          onResponderMove={(e) => setActive(chart.indexAt(e.nativeEvent.locationX))}
          onPointerMove={(e) => setActive(chart.indexAt(e.nativeEvent.offsetX))}
          onPointerLeave={() => setActive(null)}
          style={[StyleSheet.absoluteFill, webTouch]}
        />
      </View>
      <View style={styles.axis}>
        <Text style={[typography.caption, { color: colors.textSecondary }]}>
          {points[0]?.label}
        </Text>
        <Text style={[typography.caption, { color: colors.textSecondary }]}>
          {points[points.length - 1]?.label}
        </Text>
      </View>
    </View>
  );
}

const webTouch = Platform.OS === 'web' ? ({ touchAction: 'pan-y' } as object) : null;

const styles = StyleSheet.create({
  numbers: { fontVariant: ['tabular-nums'] },
  axis: { flexDirection: 'row', justifyContent: 'space-between' },
});
