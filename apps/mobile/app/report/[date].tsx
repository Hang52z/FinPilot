import { Link, Stack, useLocalSearchParams } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { Change } from '@/components/Change';
import { ErrorRow } from '@/components/ErrorRow';
import { Markdown } from '@/components/Markdown';
import { Screen } from '@/components/Screen';
import { errorKey, formatMarketDate, formatPrice } from '@/features/market/format';
import { useReport } from '@/hooks/useReports';
import { ApiError } from '@/services/api';
import type { ReportStock } from '@/services/reports';
import { useTheme } from '@/theme';

export default function ReportScreen() {
  const { date } = useLocalSearchParams<{ date: string }>();
  const { t, i18n } = useTranslation();
  const { colors, spacing, radius, typography } = useTheme();
  const report = useReport(date);
  const locale = i18n.language;
  const data = report.data?.data;
  const caption = [typography.caption, { color: colors.textSecondary }];
  const title = t('reports.latest', { date: formatMarketDate(date, locale) });

  const stock = (s: ReportStock) => {
    const currency = s.currency ?? 'USD';
    const price = (v: string) => formatPrice(v, currency, locale);
    return (
      <Link
        key={s.symbol}
        href={{ pathname: '/stock/[symbol]', params: { symbol: s.symbol } }}
        asChild
      >
        <Pressable
          accessibilityRole="link"
          style={StyleSheet.flatten([{ padding: spacing.md, gap: spacing.xs }])}
        >
          <View style={styles.row}>
            <Text style={[typography.heading, { color: colors.text }]}>{s.symbol}</Text>
            {s.close ? (
              <View style={styles.end}>
                <Text style={[typography.body, styles.numbers, { color: colors.text }]}>
                  {price(s.close)}
                </Text>
                <Change
                  pct={s.change_pct == null ? null : Number(s.change_pct)}
                  style={typography.caption}
                />
              </View>
            ) : null}
          </View>
          {!s.fresh ? (
            <Text style={[typography.caption, { color: colors.negative }]}>
              {s.error ? t('reports.unavailable') : t('reports.stale')}
              {s.date ? ` · ${formatMarketDate(s.date, locale)}` : ''}
            </Text>
          ) : null}
          {s.forecast ? (
            <Text style={caption}>
              {t('reports.forecast', {
                low: price(s.forecast.p5),
                high: price(s.forecast.p95),
                chance: `${s.forecast.downside_probability}%`,
              })}
              {s.forecast.validated ? '' : ` · ${t('reports.unvalidated')}`}
            </Text>
          ) : null}
          {s.filings?.length ? (
            <Text style={caption}>
              {t('reports.filings')}:{' '}
              {s.filings.map((f) => `${f.form} ${formatMarketDate(f.filed, locale)}`).join(', ')}
            </Text>
          ) : null}
        </Pressable>
      </Link>
    );
  };

  return (
    <Screen>
      <Stack.Screen options={{ title }} />
      {report.isError ? (
        <ErrorRow
          message={t(
            report.error instanceof ApiError && report.error.code === 'report_not_found'
              ? 'reports.notFound'
              : errorKey(report.error),
          )}
          onRetry={() => void report.refetch()}
        />
      ) : null}
      {report.isPending ? <ActivityIndicator /> : null}
      {report.data ? (
        <ScrollView contentContainerStyle={{ gap: spacing.lg }}>
          {report.data.summary ? (
            <View style={{ gap: spacing.sm }}>
              <Markdown text={report.data.summary} />
              {report.data.summary_unsupported.length > 0 ? (
                <Text style={[typography.caption, { color: colors.negative }]}>
                  {t('agent.unsupported', { numbers: report.data.summary_unsupported.join(', ') })}
                </Text>
              ) : null}
              <Text style={caption}>
                {t('reports.summaryBy', { model: report.data.model ?? '' })}
              </Text>
            </View>
          ) : null}
          <View style={{ backgroundColor: colors.surface, borderRadius: radius.md }}>
            {(data?.stocks ?? []).map((s, i) => (
              <View
                key={s.symbol}
                style={
                  i > 0 && { borderTopWidth: StyleSheet.hairlineWidth, borderColor: colors.border }
                }
              >
                {stock(s)}
              </View>
            ))}
          </View>
          {data?.portfolio ? (
            <Link href="/portfolio" asChild>
              <Pressable
                accessibilityRole="link"
                style={StyleSheet.flatten([
                  { backgroundColor: colors.surface, borderRadius: radius.md, padding: spacing.md },
                  { gap: spacing.xs },
                ])}
              >
                <Text style={caption}>{t('reports.portfolio')}</Text>
                <View style={styles.row}>
                  <Text style={[typography.heading, styles.numbers, { color: colors.text }]}>
                    {data.portfolio.total_value === null
                      ? '—'
                      : formatPrice(
                          data.portfolio.total_value,
                          data.portfolio.base_currency,
                          locale,
                        )}
                  </Text>
                  {data.portfolio.unrealized_gain_pct !== null ? (
                    <Change
                      pct={Number(data.portfolio.unrealized_gain_pct)}
                      style={typography.caption}
                    />
                  ) : null}
                </View>
                {data.portfolio.largest ? (
                  <Text style={caption}>
                    {t('reports.largest', {
                      symbol: data.portfolio.largest,
                      weight: `${data.portfolio.largest_weight}%`,
                    })}
                  </Text>
                ) : null}
              </Pressable>
            </Link>
          ) : null}
          <Text style={caption}>
            {t('reports.source', { date: formatMarketDate(report.data.market_date, locale) })}
          </Text>
        </ScrollView>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 12 },
  end: { alignItems: 'flex-end' },
  numbers: { fontVariant: ['tabular-nums'] },
});
