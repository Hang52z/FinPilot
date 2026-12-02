import { useTranslation } from 'react-i18next';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';

import { DataTable } from '@/components/DataTable';
import { ErrorRow } from '@/components/ErrorRow';
import { formatPercent, formatRatio } from '@/features/fundamentals/format';
import { forecastErrorKey } from '@/features/forecast/format';
import { errorKey, formatMarketDate } from '@/features/market/format';
import { useBacktest } from '@/hooks/useBacktest';
import { MODELS, type Horizon, type Metrics, type Model } from '@/services/forecast';
import { useTheme } from '@/theme';

type Props = { symbol: string; horizon: Horizon; model: Model; enabled: boolean };

/** How each model's past forecasts at this horizon compared with what happened. */
export function Backtest({ symbol, horizon, model, enabled }: Props) {
  const { t, i18n } = useTranslation();
  const { colors, spacing, typography } = useTheme();
  const { query, start } = useBacktest(symbol, enabled);
  const locale = i18n.language;
  const data = query.data;
  const run = data?.run;
  const result = run?.horizons.find((h) => h.horizon === horizon);
  const live = data?.live.find((l) => l.model === model && l.horizon === horizon);
  const running = data?.status === 'running' || start.isPending;
  const name = (m: Model) => t(`forecast.models.${m}`);
  const date = (d: string) => formatMarketDate(d, locale);
  const pct = (v: string | null) => (v === null ? null : formatPercent(v, locale));
  const num = (v: string | null) => (v === null ? null : formatRatio(v, locale));
  const row = (m: Model, x: Metrics | null) => ({
    label: name(m),
    cells: x
      ? [num(x.crps), num(x.mae), pct(x.coverage_90), num(x.brier), pct(x.directional_accuracy)]
      : [null, null, null, null, null],
  });
  const validated = result?.models.filter((m) => m.validated).map((m) => name(m.model)) ?? [];
  const startError = start.error ? (forecastErrorKey(start.error) ?? errorKey(start.error)) : null;

  if (!enabled) return null;

  return (
    <View style={{ gap: spacing.xs }}>
      <View style={styles.header}>
        <Text accessibilityRole="header" style={[typography.heading, { color: colors.text }]}>
          {t('backtest.title')}
        </Text>
        {data && !running && !(run && data.current) ? (
          <Pressable accessibilityRole="button" hitSlop={spacing.sm} onPress={() => start.mutate()}>
            <Text style={[typography.body, { color: colors.accent }]}>
              {t(run ? 'backtest.update' : 'backtest.run')}
            </Text>
          </Pressable>
        ) : null}
        {running ? <ActivityIndicator accessibilityLabel={t('backtest.running')} /> : null}
      </View>

      {query.isError ? (
        <ErrorRow
          message={t(errorKey(query.error))}
          onRetry={() => void query.refetch()}
          retrying={query.isFetching}
        />
      ) : null}
      {startError ? <ErrorRow message={t(startError)} /> : null}
      {data?.status === 'failed' && !start.isPending ? (
        <ErrorRow message={t('backtest.failed')} onRetry={() => start.mutate()} />
      ) : null}

      {run && result ? (
        <>
          <DataTable
            columns={[
              t('backtest.model'),
              t('backtest.crps'),
              t('backtest.mae'),
              t('backtest.coverage'),
              t('backtest.brier'),
              t('backtest.direction'),
            ]}
            rows={MODELS.map((m) => row(m, result.models.find((x) => x.model === m)?.test ?? null))}
            highlight={[MODELS.indexOf(model), 0]}
          />
          <Text style={[typography.caption, { color: colors.text }]}>
            {validated.length > 0
              ? t('backtest.validated', { models: validated.join(', '), days: horizon })
              : t('backtest.noneValidated', { days: horizon })}
            {'\n'}
            {t('backtest.selected', { model: name(result.selected) })}
          </Text>
          {live ? (
            <Text style={[typography.caption, { color: colors.text }]}>
              {t('backtest.live', {
                n: live.metrics.count,
                coverage: pct(live.metrics.coverage_90),
              })}
            </Text>
          ) : null}
          <Text style={[typography.caption, { color: colors.textSecondary }]}>
            {t('backtest.source', {
              testFrom: date(run.split_on),
              testTo: date(run.last_origin),
              validationFrom: date(run.first_origin),
              origins: run.origins,
              step: run.step,
              paths: new Intl.NumberFormat(locale).format(run.paths),
              seed: run.seed,
              asOf: date(run.data_as_of),
            })}
          </Text>
        </>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
});
