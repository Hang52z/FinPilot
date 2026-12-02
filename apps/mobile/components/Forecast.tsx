import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { Backtest } from '@/components/Backtest';
import { ErrorRow } from '@/components/ErrorRow';
import { FanChart } from '@/components/FanChart';
import { Segmented } from '@/components/Segmented';
import { StatGrid } from '@/components/StatGrid';
import { formatPercent } from '@/features/fundamentals/format';
import { forecastErrorKey, formatParameter, targetPrice } from '@/features/forecast/format';
import {
  errorKey,
  formatChangePct,
  formatMarketDate,
  formatPrice,
  sourceName,
} from '@/features/market/format';
import { useForecast } from '@/hooks/useForecast';
import type { TranslationKey } from '@/i18n';
import {
  HORIZONS,
  MODELS,
  type Forecast as Data,
  type Horizon,
  type Model,
} from '@/services/forecast';
import { useTheme } from '@/theme';

const PARAMETERS: Record<string, TranslationKey> = {
  mu: 'forecast.parameters.mu',
  sigma: 'forecast.parameters.sigma',
  omega: 'forecast.parameters.omega',
  alpha: 'forecast.parameters.alpha',
  beta: 'forecast.parameters.beta',
  nu: 'forecast.parameters.nu',
  persistence: 'forecast.parameters.persistence',
  half_life: 'forecast.parameters.halfLife',
  long_run_volatility: 'forecast.parameters.longRunVolatility',
  log_likelihood: 'forecast.parameters.logLikelihood',
};

/** Simulated price distribution over a horizon, its risk measures and target probabilities. */
export function Forecast({ symbol, enabled }: { symbol: string; enabled: boolean }) {
  const { t, i18n } = useTranslation();
  const { colors, spacing, typography } = useTheme();
  const [model, setModel] = useState<Model>('garch');
  const [horizon, setHorizon] = useState<Horizon>(30);
  const [target, setTarget] = useState<string | null>(null);
  const forecast = useForecast(symbol, { model, horizon, target }, enabled);
  const data = forecast.data;
  const locale = i18n.language;

  if (!enabled) return null;
  const pct = (v: string) => formatPercent(v, locale);
  const price = (v: string) => formatPrice(v, 'USD', locale);

  return (
    <View style={{ gap: spacing.md }}>
      <View style={styles.header}>
        <Text accessibilityRole="header" style={[typography.heading, { color: colors.text }]}>
          {t('forecast.title')}
        </Text>
        <Segmented
          options={HORIZONS.map(String) as `${Horizon}`[]}
          value={`${horizon}`}
          onChange={(h) => setHorizon(Number(h) as Horizon)}
          label={(h) => t('forecast.horizon', { days: h })}
        />
      </View>

      {forecast.isError ? (
        <ErrorRow
          message={t(forecastErrorKey(forecast.error) ?? errorKey(forecast.error))}
          onRetry={forecastErrorKey(forecast.error) ? undefined : () => void forecast.refetch()}
          retrying={forecast.isFetching}
        />
      ) : null}
      {forecast.isPending && !forecast.isError ? <ActivityIndicator /> : null}

      {data ? (
        <>
          <FanChart
            price={Number(data.price)}
            bands={data.bands}
            label={t('forecast.chart', { days: data.horizon })}
            describe={(day, band) =>
              band
                ? t('forecast.day', {
                    day,
                    low: price(band.p5),
                    high: price(band.p95),
                    median: price(band.p50),
                  })
                : t('forecast.today', { price: price(data.price) })
            }
          />
          <Segmented
            options={MODELS}
            value={model}
            onChange={setModel}
            label={(m) => t(`forecast.models.${m}`)}
          />
          {data.fallback ? (
            <Text style={[typography.caption, { color: colors.negative }]}>
              {t('forecast.fallback', {
                model: t(`forecast.models.${data.model}`),
                used: t(`forecast.models.${data.used_model}`),
              })}
            </Text>
          ) : null}
          <StatGrid
            stats={[
              {
                label: t('forecast.range'),
                value: `${price(data.quantiles.p5)} – ${price(data.quantiles.p95)}`,
              },
              { label: t('forecast.median'), value: price(data.quantiles.p50) },
              {
                label: t('forecast.expectedReturn'),
                value: formatChangePct(Number(data.expected_return)),
              },
              { label: t('forecast.volatility'), value: pct(data.volatility) },
              { label: t('forecast.probabilityOfLoss'), value: pct(data.probability_of_loss) },
              { label: t('forecast.downside'), value: pct(data.downside_probability) },
              { label: t('forecast.var'), value: pct(data.var) },
              { label: t('forecast.cvar'), value: pct(data.cvar) },
              { label: t('forecast.drawdownMedian'), value: pct(data.max_drawdown.p50) },
              { label: t('forecast.drawdownP95'), value: pct(data.max_drawdown.p95) },
            ]}
          />
          <Target data={data} onSubmit={setTarget} />
          <Details data={data} />
          <Text style={[typography.caption, { color: colors.textSecondary }]}>
            {t('forecast.source', {
              model: t(`forecast.models.${data.used_model}`),
              paths: new Intl.NumberFormat(locale).format(data.paths),
              seed: data.seed,
              from: formatMarketDate(data.data_from, locale),
              to: formatMarketDate(data.data_as_of, locale),
              generated: new Intl.DateTimeFormat(locale, {
                dateStyle: 'medium',
                timeStyle: 'short',
              }).format(new Date(data.created_at)),
              source: sourceName(data.source),
            })}
            {'\n'}
            {t(data.validated ? 'forecast.validated' : 'forecast.notValidated')}
          </Text>
        </>
      ) : null}
      <Backtest symbol={symbol} horizon={horizon} model={model} enabled={data !== undefined} />
    </View>
  );
}

function Target({ data, onSubmit }: { data: Data; onSubmit: (target: string | null) => void }) {
  const { t, i18n } = useTranslation();
  const { colors, radius, spacing, typography } = useTheme();
  const [text, setText] = useState(data.target?.price ?? '');
  const typed = useRef(text); // read on submit, which can fire before a re-render
  const [invalid, setInvalid] = useState(false);
  const price = (v: string) => formatPrice(v, 'USD', i18n.language);

  const submit = () => {
    const value = typed.current.trim();
    const parsed = value === '' ? null : targetPrice(value);
    setInvalid(value !== '' && parsed === null);
    if (value === '' || parsed !== null) onSubmit(parsed);
  };

  const target = data.target;
  const above = target ? Number(target.price) >= Number(data.price) : true;

  return (
    <View style={{ gap: spacing.xs }}>
      <View style={styles.header}>
        <Text style={[typography.caption, styles.grow, { color: colors.textSecondary }]}>
          {t('forecast.target')}
        </Text>
        <TextInput
          accessibilityLabel={t('forecast.target')}
          inputMode="decimal"
          onBlur={submit}
          onChangeText={(v) => {
            typed.current = v;
            setText(v);
            setInvalid(false);
          }}
          onSubmitEditing={submit}
          placeholder={price(data.price)}
          placeholderTextColor={colors.textSecondary}
          returnKeyType="done"
          value={text}
          style={[
            typography.caption,
            styles.input,
            {
              backgroundColor: colors.surface,
              borderRadius: radius.sm,
              color: colors.text,
              paddingHorizontal: spacing.sm,
              paddingVertical: spacing.xs + 2,
              borderColor: invalid ? colors.negative : 'transparent',
            },
          ]}
        />
      </View>
      {invalid ? (
        <Text
          accessibilityLiveRegion="polite"
          style={[typography.caption, { color: colors.negative }]}
        >
          {t('forecast.invalidTarget')}
        </Text>
      ) : null}
      {target ? (
        <StatGrid
          stats={[
            {
              label: t(above ? 'forecast.endAbove' : 'forecast.endBelow', {
                price: price(target.price),
              }),
              value: formatPercent(target.end_probability, i18n.language),
            },
            {
              label: t(above ? 'forecast.touchAbove' : 'forecast.touchBelow', {
                price: price(target.price),
                days: data.horizon,
              }),
              value: formatPercent(target.touch_probability, i18n.language),
            },
          ]}
        />
      ) : null}
    </View>
  );
}

function Details({ data }: { data: Data }) {
  const { t, i18n } = useTranslation();
  const { colors, spacing, typography } = useTheme();
  const [open, setOpen] = useState(false);
  const locale = i18n.language;
  const pct = (v: string | null) => (v === null ? null : formatPercent(v, locale));
  const num = (v: string | number) => formatParameter(Number(v), locale);
  const s = data.statistics;

  return (
    <View style={{ gap: spacing.xs }}>
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        hitSlop={spacing.sm}
        onPress={() => setOpen(!open)}
      >
        <Text style={[typography.body, { color: colors.accent }]}>
          {t(open ? 'forecast.hideDetails' : 'forecast.showDetails')}
        </Text>
      </Pressable>
      {open ? (
        <>
          <StatGrid
            stats={Object.entries(PARAMETERS)
              .filter(([key]) => key in data.parameters)
              .map(([key, label]) => ({ label: t(label), value: num(data.parameters[key]) }))}
          />
          <StatGrid
            stats={[
              { label: t('forecast.stats.observations'), value: num(s.observations) },
              { label: t('forecast.stats.annualVolatility'), value: pct(s.annual_volatility) },
              { label: t('forecast.stats.volatility21d'), value: pct(s.rolling_volatility_21d) },
              { label: t('forecast.stats.volatility63d'), value: pct(s.rolling_volatility_63d) },
              { label: t('forecast.stats.skewness'), value: num(s.skewness) },
              { label: t('forecast.stats.kurtosis'), value: num(s.excess_kurtosis) },
              { label: t('forecast.stats.maxDrawdown'), value: pct(s.max_drawdown) },
              { label: t('forecast.stats.currentDrawdown'), value: pct(s.current_drawdown) },
              { label: t('forecast.stats.outliers'), value: num(s.outliers) },
              { label: t('forecast.stats.gaps'), value: num(s.gaps) },
            ]}
          />
        </>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
  grow: { flex: 1 },
  input: { width: 96, textAlign: 'right', borderWidth: 1, fontVariant: ['tabular-nums'] },
});
