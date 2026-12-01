import { useState } from 'react';
import { type AccessibilityActionEvent, Platform, StyleSheet, Text, View } from 'react-native';
import Svg, { Line, Path } from 'react-native-svg';

import { fanGeometry } from '@/features/forecast/fan';
import type { Band } from '@/services/forecast';
import { useLayout, useTheme } from '@/theme';

type Props = {
  price: number;
  bands: Band[];
  /** Accessible name, e.g. "30-day forecast". */
  label: string;
  /** Text for a day; `band` is null for today. */
  describe: (day: number, band: Band | null) => string;
};

const PADDING = 8;

/**
 * Fan chart of simulated prices: 5th–95th and 25th–75th percentile bands and the median.
 * Shows the last day; hover, touch or the screen reader's adjust actions show any other day.
 */
export function FanChart({ price, bands, label, describe }: Props) {
  const { colors, spacing, typography } = useTheme();
  const { chartHeight: height } = useLayout();
  const [width, setWidth] = useState(0);
  const [active, setActive] = useState<number | null>(null);
  const fan = fanGeometry(price, bands, { width, height, padding: PADDING });
  const day = active ?? bands.length;
  const text = describe(day, day === 0 ? null : bands[day - 1]);

  const step = (e: AccessibilityActionEvent) => {
    const delta = e.nativeEvent.actionName === 'increment' ? 1 : -1;
    setActive(Math.min(bands.length, Math.max(0, day + delta)));
  };

  return (
    <View style={{ gap: spacing.xs }}>
      <Text numberOfLines={1} style={[typography.caption, styles.numbers, { color: colors.text }]}>
        {text}
      </Text>
      <View style={{ height }} onLayout={(e) => setWidth(e.nativeEvent.layout.width)}>
        {width > 0 ? (
          <Svg width={width} height={height}>
            <Path d={fan.outer} fill={colors.accent} fillOpacity={0.12} />
            <Path d={fan.inner} fill={colors.accent} fillOpacity={0.24} />
            <Path d={fan.median} stroke={colors.accent} strokeWidth={1.5} fill="none" />
            <Line
              x1={0}
              x2={width}
              y1={fan.y(price)}
              y2={fan.y(price)}
              stroke={colors.border}
              strokeDasharray="4 4"
            />
            {active !== null ? (
              <Line
                x1={fan.x(day)}
                x2={fan.x(day)}
                y1={0}
                y2={height}
                stroke={colors.textSecondary}
                strokeWidth={1}
              />
            ) : null}
          </Svg>
        ) : null}
        <View
          testID="fan-chart"
          accessible
          accessibilityRole="adjustable"
          accessibilityLabel={label}
          accessibilityValue={{ text }}
          accessibilityActions={[{ name: 'increment' }, { name: 'decrement' }]}
          onAccessibilityAction={step}
          onStartShouldSetResponder={() => true}
          onResponderGrant={(e) => setActive(fan.dayAt(e.nativeEvent.locationX))}
          onResponderMove={(e) => setActive(fan.dayAt(e.nativeEvent.locationX))}
          onResponderRelease={() => setActive(null)}
          onPointerMove={(e) => setActive(fan.dayAt(e.nativeEvent.offsetX))}
          onPointerLeave={() => setActive(null)}
          style={[StyleSheet.absoluteFill, webTouch]}
        />
      </View>
    </View>
  );
}

const webTouch = Platform.OS === 'web' ? ({ touchAction: 'pan-y' } as object) : null;

const styles = StyleSheet.create({
  numbers: { fontVariant: ['tabular-nums'] },
});
