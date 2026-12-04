import { Link } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { FanChart } from '@/components/FanChart';
import { formatPercent } from '@/features/fundamentals/format';
import { formatChangePct, formatMarketDate, formatPrice } from '@/features/market/format';
import type { Card } from '@/services/agent';
import { useTheme } from '@/theme';

/** The data a tool returned, drawn next to the answer that uses it. */
export function ToolCard({ card }: { card: Card }) {
  const { t, i18n } = useTranslation();
  const { colors, spacing, radius, typography } = useTheme();
  const locale = i18n.language;
  const box = { backgroundColor: colors.surface, borderRadius: radius.md, padding: spacing.md };
  const caption = [typography.caption, { color: colors.textSecondary }];
  const value = [typography.body, styles.numbers, { color: colors.text }];

  switch (card.type) {
    case 'quote':
      return (
        <Link href={{ pathname: '/stock/[symbol]', params: { symbol: card.symbol } }} asChild>
          <Pressable accessibilityRole="link" style={StyleSheet.flatten([box, styles.row])}>
            <View style={styles.grow}>
              <Text style={[typography.heading, { color: colors.text }]}>{card.symbol}</Text>
              <Text numberOfLines={1} style={caption}>
                {card.name}
              </Text>
            </View>
            <View style={styles.end}>
              <Text style={value}>{formatPrice(card.close, card.currency, locale)}</Text>
              <Text style={caption}>
                {card.change_pct === null ? '' : `${formatChangePct(Number(card.change_pct))} · `}
                {formatMarketDate(card.date, locale)}
              </Text>
            </View>
          </Pressable>
        </Link>
      );
    case 'valuation':
      return (
        <View style={[box, { gap: spacing.xs }]}>
          <Text style={[typography.heading, { color: colors.text }]}>{card.symbol}</Text>
          {(
            [
              ['agent.dcfValue', card.dcf_value_per_share, 'money'],
              ['agent.impliedGrowth', card.implied_growth_pct, 'percent'],
              ['agent.price', card.price, 'money'],
            ] as const
          ).map(([label, v, kind]) => (
            <View key={label} style={styles.row}>
              <Text style={caption}>{t(label)}</Text>
              <Text style={value}>
                {v === null
                  ? '—'
                  : kind === 'money'
                    ? formatPrice(v, card.currency, locale)
                    : formatPercent(v, locale)}
              </Text>
            </View>
          ))}
        </View>
      );
    case 'forecast': {
      const price = (v: string) => formatPrice(v, 'USD', locale);
      return (
        <View style={[box, { gap: spacing.sm }]}>
          <FanChart
            price={Number(card.price)}
            bands={card.bands}
            label={`${card.symbol} · ${t('forecast.chart', { days: card.horizon })}`}
            describe={(day, band) =>
              band
                ? t('forecast.day', {
                    day,
                    low: price(band.p5),
                    high: price(band.p95),
                    median: price(band.p50),
                  })
                : t('forecast.today', { price: price(card.price) })
            }
          />
          <Text style={caption}>
            {card.symbol} · {t('forecast.chart', { days: card.horizon })} ·{' '}
            {t(`forecast.models.${card.model as 'garch'}`)} ·{' '}
            {formatMarketDate(card.data_as_of, locale)}
          </Text>
          <Text
            style={[typography.caption, { color: card.validated ? colors.text : colors.negative }]}
          >
            {t(card.validated ? 'agent.validated' : 'agent.unvalidated')}
          </Text>
        </View>
      );
    }
    case 'portfolio':
      return (
        <Link href="/portfolio" asChild>
          <Pressable accessibilityRole="link" style={StyleSheet.flatten([box, styles.row])}>
            <View style={styles.grow}>
              <Text style={caption}>{t('agent.totalValue')}</Text>
              <Text style={value}>
                {card.total_value === null
                  ? '—'
                  : formatPrice(card.total_value, card.base_currency, locale)}
              </Text>
            </View>
            <View style={styles.end}>
              {card.unrealized_gain_pct !== null && (
                <Text style={value}>{formatChangePct(Number(card.unrealized_gain_pct))}</Text>
              )}
              <Text style={caption}>{t('agent.holdings', { count: card.holdings })}</Text>
            </View>
          </Pressable>
        </Link>
      );
  }
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 12 },
  grow: { flexShrink: 1 },
  end: { alignItems: 'flex-end' },
  numbers: { fontVariant: ['tabular-nums'] },
});
