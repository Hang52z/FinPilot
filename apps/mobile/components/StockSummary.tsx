import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { StatGrid } from '@/components/StatGrid';
import { formatCompact, formatPrice } from '@/features/market/format';
import type { TranslationKey } from '@/i18n';
import type { Stock, StockStats } from '@/services/market';
import { useTheme } from '@/theme';

type Cell = [TranslationKey, (s: StockStats) => string | null];

/** Pairs share a row: left and right column. */
function cells(currency: string, locale: string): Cell[] {
  const price = (v: string | null) => (v === null ? null : formatPrice(v, currency, locale));
  return [
    ['market.stats.open', (s) => price(s.open)],
    ['market.stats.previousClose', (s) => price(s.previous_close)],
    ['market.stats.high', (s) => price(s.high)],
    ['market.stats.low', (s) => price(s.low)],
    ['market.stats.yearHigh', (s) => price(s.year_high)],
    ['market.stats.yearLow', (s) => price(s.year_low)],
    ['market.stats.volume', (s) => formatCompact(s.volume, locale)],
    ['market.stats.averageVolume', (s) => formatCompact(s.average_volume, locale)],
  ];
}

const ABOUT_PREVIEW_LINES = 4;

export function StockSummary({ stock }: { stock: Stock }) {
  const { t, i18n } = useTranslation();
  const { colors, spacing, typography } = useTheme();
  const [expanded, setExpanded] = useState(false);
  const [truncated, setTruncated] = useState(false);
  const { stats } = stock;

  return (
    <View style={{ gap: spacing.lg }}>
      {stats ? (
        <StatGrid
          stats={cells(stock.currency, i18n.language).map(([key, value]) => ({
            label: t(key),
            value: value(stats),
          }))}
        />
      ) : null}

      {stock.description ? (
        <View style={{ gap: spacing.xs }}>
          <Text accessibilityRole="header" style={[typography.heading, { color: colors.text }]}>
            {t('market.about')}
          </Text>
          <Text
            numberOfLines={expanded ? undefined : ABOUT_PREVIEW_LINES}
            onTextLayout={(e) => {
              if (!expanded) setTruncated(e.nativeEvent.lines.length >= ABOUT_PREVIEW_LINES);
            }}
            style={[typography.body, styles.about, { color: colors.textSecondary }]}
          >
            {stock.description}
          </Text>
          {truncated || expanded ? (
            <Pressable
              accessibilityRole="button"
              hitSlop={spacing.sm}
              onPress={() => setExpanded(!expanded)}
            >
              <Text style={[typography.body, { color: colors.accent }]}>
                {t(expanded ? 'market.less' : 'market.more')}
              </Text>
            </Pressable>
          ) : null}
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  about: { lineHeight: 24 },
});
