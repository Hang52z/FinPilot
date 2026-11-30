import { useState } from 'react';
import {
  type AccessibilityActionEvent,
  type GestureResponderEvent,
  Platform,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import Svg, { Circle, Line, Path } from 'react-native-svg';

import { chartGeometry } from '@/features/market/chart';
import { useLayout, useTheme } from '@/theme';

export type ChartPoint = { date: string; value: number };

type Props = {
  points: ChartPoint[];
  /** Accessible summary of the whole chart, e.g. "NVDA 1Y ▲ +12.30%". */
  label: string;
  /** Text for one point, shown above the chart while hovering or dragging. */
  describe: (point: ChartPoint) => string;
};

const PADDING = 8;
const LABEL_HEIGHT = 20;

/**
 * Line chart. Hover (mouse) or press and drag (touch) to read any day's value;
 * screen readers step through points with the adjust actions.
 */
export function PriceChart({ points, label, describe }: Props) {
  const { colors, typography } = useTheme();
  const { chartHeight: height } = useLayout();
  const [width, setWidth] = useState(0);
  const [active, setActive] = useState<number | null>(null);

  const values = points.map((p) => p.value);
  const first = values[0] ?? 0;
  const last = values[values.length - 1] ?? 0;
  const stroke = last > first ? colors.positive : last < first ? colors.negative : colors.text;
  const chart = chartGeometry(values, { width, height, padding: PADDING });
  const point = active === null ? null : points[active];

  const track = (e: GestureResponderEvent) => setActive(chart.indexAt(e.nativeEvent.locationX));
  const step = (e: AccessibilityActionEvent) => {
    const from = active ?? points.length - 1;
    const delta = e.nativeEvent.actionName === 'increment' ? 1 : -1;
    setActive(Math.min(points.length - 1, Math.max(0, from + delta)));
  };

  const activeX = active === null ? 0 : chart.x(active);
  const labelSide = activeX < width / 2 ? { left: activeX } : { right: width - activeX };

  return (
    <View>
      <View style={{ height: LABEL_HEIGHT }}>
        {point ? (
          <Text
            numberOfLines={1}
            style={[
              typography.caption,
              styles.label,
              labelSide,
              { color: colors.text, fontVariant: ['tabular-nums'] },
            ]}
          >
            {describe(point)}
          </Text>
        ) : null}
      </View>
      <View style={{ height }} onLayout={(e) => setWidth(e.nativeEvent.layout.width)}>
        {width > 0 && chart.path !== '' ? (
          <Svg width={width} height={height}>
            <Path
              d={chart.path}
              stroke={stroke}
              strokeWidth={1.5}
              fill="none"
              strokeLinejoin="round"
            />
            {point && active !== null ? (
              <>
                <Line
                  x1={activeX}
                  x2={activeX}
                  y1={0}
                  y2={height}
                  stroke={colors.border}
                  strokeWidth={1}
                />
                <Circle
                  cx={activeX}
                  cy={chart.y(point.value)}
                  r={4}
                  fill={stroke}
                  stroke={colors.background}
                  strokeWidth={2}
                />
              </>
            ) : null}
          </Svg>
        ) : null}
        {/* Childless overlay so pointer positions are relative to the chart itself. */}
        <View
          testID="price-chart"
          accessible
          accessibilityRole="adjustable"
          accessibilityLabel={label}
          accessibilityValue={point ? { text: describe(point) } : undefined}
          accessibilityActions={[{ name: 'increment' }, { name: 'decrement' }]}
          onAccessibilityAction={step}
          onStartShouldSetResponder={() => true}
          onMoveShouldSetResponder={() => true}
          onResponderTerminationRequest={() => false}
          onResponderGrant={track}
          onResponderMove={track}
          onResponderRelease={() => setActive(null)}
          onResponderTerminate={() => setActive(null)}
          onPointerMove={(e) => setActive(chart.indexAt(e.nativeEvent.offsetX))}
          onPointerLeave={() => setActive(null)}
          style={[StyleSheet.absoluteFill, webTouch]}
        />
      </View>
    </View>
  );
}

// Browsers start a page scroll on touch unless told otherwise: keep vertical scrolling,
// hand horizontal drags to the chart.
const webTouch = Platform.OS === 'web' ? ({ touchAction: 'pan-y' } as object) : null;

const styles = StyleSheet.create({
  label: { position: 'absolute', top: 0 },
});
