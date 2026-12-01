import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, Linking, Pressable, StyleSheet, Text, View } from 'react-native';

import { BarChart } from '@/components/BarChart';
import { ErrorRow } from '@/components/ErrorRow';
import { Segmented } from '@/components/Segmented';
import { StatGrid, type Stat } from '@/components/StatGrid';
import {
  filingKind,
  formatMoney,
  formatPercent,
  formatRatio,
  fundamentalsErrorKey,
  fundamentalsSource,
  isCompanyNotFound,
  periodLabel,
} from '@/features/fundamentals/format';
import {
  formatChangePct,
  formatCompact,
  formatMarketDate,
  formatPrice,
} from '@/features/market/format';
import { useFilings, useFundamentals } from '@/hooks/useFundamentals';
import type { TranslationKey } from '@/i18n';
import {
  PERIODS,
  type Filing,
  type Fundamentals as Data,
  type Period,
} from '@/services/fundamentals';
import { useTheme } from '@/theme';

const CHART_METRICS = ['revenue', 'net_income', 'free_cash_flow'] as const;
type ChartMetric = (typeof CHART_METRICS)[number];
const CHART_LABELS: Record<ChartMetric, TranslationKey> = {
  revenue: 'fundamentals.metrics.revenue',
  net_income: 'fundamentals.metrics.netIncome',
  free_cash_flow: 'fundamentals.metrics.freeCashFlow',
};
const CHART_PERIODS = 8;
const FILINGS_PREVIEW = 6;

function stats(
  data: Data,
  latest: Period | undefined,
  t: (k: TranslationKey) => string,
  locale: string,
): Stat[] {
  const money = (v: { value: string } | null | undefined) =>
    v ? formatMoney(v.value, data.currency, locale) : null;
  const pct = (v: string | null | undefined) => (v == null ? null : formatPercent(v, locale));
  const growth = (v: string | null | undefined) => (v == null ? null : formatChangePct(Number(v)));
  const ratio = (v: string | null) => (v === null ? null : formatRatio(v, locale));
  const { valuation: val } = data;
  const rows: [TranslationKey, string | null][] = [
    ['fundamentals.metrics.revenue', money(latest?.revenue)],
    ['fundamentals.metrics.netIncome', money(latest?.net_income)],
    ['fundamentals.metrics.grossMargin', pct(latest?.gross_margin)],
    ['fundamentals.metrics.operatingMargin', pct(latest?.operating_margin)],
    ['fundamentals.metrics.revenueGrowth', growth(latest?.revenue_growth)],
    ['fundamentals.metrics.earningsGrowth', growth(latest?.earnings_growth)],
    [
      'fundamentals.metrics.eps',
      latest?.eps_diluted ? formatPrice(latest.eps_diluted.value, data.currency, locale) : null,
    ],
    ['fundamentals.metrics.freeCashFlow', money(latest?.free_cash_flow)],
    ['fundamentals.metrics.cash', money(latest?.cash)],
    ['fundamentals.metrics.longTermDebt', money(latest?.long_term_debt)],
    [
      'fundamentals.metrics.marketCap',
      val.market_cap ? formatMoney(val.market_cap, data.currency, locale) : null,
    ],
    [
      'fundamentals.metrics.shares',
      val.shares_outstanding ? formatCompact(Number(val.shares_outstanding.value), locale) : null,
    ],
    ['fundamentals.metrics.pe', ratio(val.pe)],
    ['fundamentals.metrics.priceToFcf', ratio(val.price_to_fcf)],
  ];
  return rows.map(([key, value]) => ({ label: t(key), value }));
}

/** Financial statements from SEC filings: key metrics, trends and the filing timeline. */
export function Fundamentals({ symbol, enabled }: { symbol: string; enabled: boolean }) {
  const { t, i18n } = useTranslation();
  const { colors, spacing, typography } = useTheme();
  const [period, setPeriod] = useState<(typeof PERIODS)[number]>('annual');
  const [metric, setMetric] = useState<ChartMetric>('revenue');
  const fundamentals = useFundamentals(symbol, period, enabled);
  const filings = useFilings(symbol, enabled);
  const locale = i18n.language;

  // Funds and other securities without SEC financial statements have no section.
  const noStatements =
    isCompanyNotFound(fundamentals.error) ||
    (period === 'annual' && fundamentals.data?.periods.length === 0);
  if (!enabled || noStatements) return null;

  const data = fundamentals.data;
  const latest = data?.periods[data.periods.length - 1];
  const recent = data?.periods.slice(-CHART_PERIODS) ?? [];
  const points = recent.map((p) => ({
    label: periodLabel(p, t),
    value: p[metric] ? Number(p[metric].value) : null,
  }));

  return (
    <View style={{ gap: spacing.md }}>
      <View style={styles.header}>
        <Text accessibilityRole="header" style={[typography.heading, { color: colors.text }]}>
          {t('fundamentals.title')}
        </Text>
        <Segmented
          options={PERIODS}
          value={period}
          onChange={setPeriod}
          label={(p) => t(`fundamentals.${p}`)}
        />
      </View>

      {fundamentals.isError ? (
        <ErrorRow
          message={t(fundamentalsErrorKey(fundamentals.error))}
          onRetry={() => void fundamentals.refetch()}
          retrying={fundamentals.isFetching}
        />
      ) : null}
      {fundamentals.isPending ? <ActivityIndicator /> : null}

      {data && latest ? (
        <>
          <StatGrid stats={stats(data, latest, t, locale)} />
          <Text style={[typography.caption, { color: colors.textSecondary }]}>
            {t('fundamentals.source', {
              period: periodLabel(latest, t),
              end: formatMarketDate(latest.end, locale),
              form: latest.form,
              filed: formatMarketDate(latest.filed, locale),
              source: fundamentalsSource(data.source),
            })}
          </Text>
          {points.some((p) => p.value !== null) ? (
            <BarChart
              points={points}
              label={t(CHART_LABELS[metric])}
              describe={(p) =>
                `${p.label} · ${p.value === null ? '—' : formatMoney(String(p.value), data.currency, locale)}`
              }
            />
          ) : null}
          <Segmented
            options={CHART_METRICS}
            value={metric}
            onChange={setMetric}
            label={(m) => t(CHART_LABELS[m])}
          />
        </>
      ) : null}

      {filings.data ? <FilingList filings={filings.data.filings} /> : null}
    </View>
  );
}

function FilingList({ filings }: { filings: Filing[] }) {
  const { t, i18n } = useTranslation();
  const { colors, spacing, typography } = useTheme();
  const [expanded, setExpanded] = useState(false);
  const reports = filings.flatMap((f) => {
    const kind = filingKind(f);
    return kind ? [{ filing: f, kind }] : [];
  });
  if (reports.length === 0) return null;
  const shown = expanded ? reports : reports.slice(0, FILINGS_PREVIEW);

  return (
    <View style={{ gap: spacing.xs }}>
      <Text accessibilityRole="header" style={[typography.heading, { color: colors.text }]}>
        {t('fundamentals.filings')}
      </Text>
      {shown.map(({ filing, kind }) => {
        const filed = formatMarketDate(filing.filed, i18n.language);
        return (
          <Pressable
            key={filing.accession}
            accessibilityRole="link"
            accessibilityLabel={`${filing.form} ${t(kind)} ${filed}`}
            onPress={() => void Linking.openURL(filing.url)}
            style={[styles.filing, { paddingVertical: spacing.sm + 2, borderColor: colors.border }]}
          >
            <Text style={[typography.caption, styles.form, { color: colors.text }]}>
              {filing.form}
            </Text>
            <Text style={[typography.caption, styles.kind, { color: colors.textSecondary }]}>
              {t(kind)}
            </Text>
            <Text style={[typography.caption, styles.numbers, { color: colors.textSecondary }]}>
              {filed}
            </Text>
          </Pressable>
        );
      })}
      {reports.length > FILINGS_PREVIEW ? (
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
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  filing: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    borderBottomWidth: StyleSheet.hairlineWidth,
  },
  form: { width: 48, fontWeight: '600' },
  kind: { flex: 1 },
  numbers: { fontVariant: ['tabular-nums'] },
});
