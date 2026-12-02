import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { DataTable } from '@/components/DataTable';
import { ErrorRow } from '@/components/ErrorRow';
import { Segmented } from '@/components/Segmented';
import { formatPercent, formatRatio } from '@/features/fundamentals/format';
import {
  errorKey,
  formatChangePct,
  formatMarketDate,
  formatPrice,
  sourceName,
} from '@/features/market/format';
import {
  sameAssumptions,
  strategiesErrorKey,
  validateAssumptions,
  type FieldError,
  type FieldKey,
} from '@/features/strategies/assumptions';
import { useStrategies } from '@/hooks/useStrategies';
import {
  DEFAULT_ASSUMPTIONS,
  MODES,
  PERIODS,
  STAGED_MONTHS,
  type Assumptions,
  type Mode,
  type Period,
  type StagedMonths,
  type Strategies as Data,
  type Strategy,
} from '@/services/strategies';
import { useTheme } from '@/theme';

/** Benchmark strategies replayed on past closes, with trading costs. */
export function Strategies({ symbol, enabled }: { symbol: string; enabled: boolean }) {
  const { t } = useTranslation();
  const { colors, spacing, typography } = useTheme();
  const [years, setYears] = useState<Period>(5);
  const [mode, setMode] = useState<Mode>('staged');
  const [months, setMonths] = useState<StagedMonths>(12);
  const [assumptions, setAssumptions] = useState<Assumptions>(DEFAULT_ASSUMPTIONS);
  const query = useStrategies(symbol, { years, mode, months, assumptions }, enabled);
  const data = query.data;

  if (!enabled) return null;
  const specific = strategiesErrorKey(query.error);

  return (
    <View style={{ gap: spacing.md }}>
      <View style={styles.row}>
        <Text accessibilityRole="header" style={[typography.heading, { color: colors.text }]}>
          {t('strategies.title')}
        </Text>
        <Segmented
          options={PERIODS.map(String) as `${Period}`[]}
          value={`${years}`}
          onChange={(y) => setYears(Number(y) as Period)}
          label={(y) => t('strategies.years', { years: y })}
        />
      </View>
      <View style={[styles.row, styles.wrap]}>
        <Segmented
          options={MODES}
          value={mode}
          onChange={setMode}
          label={(m) => t(`strategies.modes.${m}`)}
        />
        {mode === 'staged' ? (
          <Segmented
            options={STAGED_MONTHS.map(String) as `${StagedMonths}`[]}
            value={`${months}`}
            onChange={(m) => setMonths(Number(m) as StagedMonths)}
            label={(m) => t('strategies.months', { months: m })}
          />
        ) : null}
      </View>

      {query.isError ? (
        <ErrorRow
          message={t(specific ?? errorKey(query.error))}
          onRetry={specific ? undefined : () => void query.refetch()}
          retrying={query.isFetching}
        />
      ) : null}
      {query.isPending && !query.isError ? <ActivityIndicator /> : null}

      {data ? (
        <>
          <Results data={data} />
          <AssumptionsForm
            value={assumptions}
            monthly={mode === 'monthly'}
            onApply={setAssumptions}
          />
          <Caption data={data} />
        </>
      ) : null}
    </View>
  );
}

function Results({ data }: { data: Data }) {
  const { t, i18n } = useTranslation();
  const locale = i18n.language;
  const all = data.strategies;
  const money = (v: string) => formatPrice(v, data.currency, locale);
  const pct = (v: string) => formatPercent(v, locale);
  const ratio = (v: string | null) => (v === null ? null : formatRatio(v, locale));
  const line = (label: string, cell: (s: Strategy) => string | null) => ({
    label,
    cells: all.map(cell),
  });

  return (
    <DataTable
      columns={['', ...all.map((s) => t(`strategies.names.${s.strategy}`))]}
      rows={[
        line(t('strategies.finalValue'), (s) => money(s.final_value)),
        line(t('strategies.totalReturn'), (s) => formatChangePct(Number(s.total_return))),
        line(t('strategies.annualReturn'), (s) => formatChangePct(Number(s.annual_return))),
        line(t('strategies.maxDrawdown'), (s) => pct(s.max_drawdown)),
        line(t('strategies.sharpe'), (s) => ratio(s.sharpe)),
        line(t('strategies.sortino'), (s) => ratio(s.sortino)),
        line(t('strategies.cvar'), (s) => pct(s.cvar)),
        line(t('strategies.trades'), (s) => String(s.trades)),
        line(t('strategies.costs'), (s) => money(s.costs)),
      ]}
    />
  );
}

function Caption({ data }: { data: Data }) {
  const { t, i18n } = useTranslation();
  const { colors, typography } = useTheme();
  const locale = i18n.language;
  const money = (v: string) => formatPrice(v, data.currency, locale);
  const plan =
    data.mode === 'monthly'
      ? t('strategies.plan.monthly', {
          monthly: money(data.monthly ?? '0'),
          months: data.months,
          total: money(data.contributed),
        })
      : t(`strategies.plan.${data.mode}`, {
          capital: money(data.contributed),
          months: data.months,
          tranche: formatPercent(data.tranche ?? '0', locale),
        });

  return (
    <Text style={[typography.caption, { color: colors.textSecondary }]}>
      {plan}
      {'\n'}
      {t('strategies.source', {
        from: formatMarketDate(data.data_from, locale),
        to: formatMarketDate(data.data_as_of, locale),
        source: sourceName(data.source),
      })}
      {'\n'}
      {t('strategies.notice')}
    </Text>
  );
}

type FormProps = { value: Assumptions; monthly: boolean; onApply: (a: Assumptions) => void };

function AssumptionsForm({ value, monthly, onApply }: FormProps) {
  const { t } = useTranslation();
  const { colors, radius, spacing, typography } = useTheme();
  const [draft, setDraft] = useState<Assumptions>(value);
  const [errors, setErrors] = useState<Partial<Record<FieldKey, FieldError>>>({});
  // Submit can fire in the same tick as the last keystroke, before a re-render: read the ref.
  const latest = useRef(draft);
  const fields: FieldKey[] = monthly
    ? ['monthly', 'fee', 'slippage', 'dip']
    : ['fee', 'slippage', 'dip'];

  const edit = (key: FieldKey, text: string) => {
    latest.current = { ...latest.current, [key]: text };
    setDraft(latest.current);
  };
  const apply = () => {
    const result = validateAssumptions(latest.current);
    setErrors(result.errors);
    if (result.assumptions && !sameAssumptions(result.assumptions, value)) {
      onApply(result.assumptions);
    }
  };
  const reset = () => {
    latest.current = DEFAULT_ASSUMPTIONS;
    setDraft(DEFAULT_ASSUMPTIONS);
    setErrors({});
    onApply(DEFAULT_ASSUMPTIONS);
  };

  return (
    <View>
      {fields.map((key) => {
        const label = t(`strategies.assumptions.${key}`);
        const error = errors[key];
        return (
          <View
            key={key}
            style={[styles.field, { paddingVertical: spacing.xs, borderColor: colors.border }]}
          >
            <View style={styles.row}>
              <Text style={[typography.caption, styles.grow, { color: colors.textSecondary }]}>
                {label}
              </Text>
              <TextInput
                accessibilityLabel={label}
                inputMode="decimal"
                onBlur={apply}
                onChangeText={(text) => edit(key, text)}
                onSubmitEditing={apply}
                returnKeyType="done"
                selectTextOnFocus
                value={draft[key]}
                style={[
                  typography.caption,
                  styles.input,
                  {
                    backgroundColor: colors.surface,
                    borderRadius: radius.sm,
                    color: colors.text,
                    paddingHorizontal: spacing.sm,
                    paddingVertical: spacing.xs + 2,
                    borderColor: error ? colors.negative : 'transparent',
                  },
                ]}
              />
              <Text style={[typography.caption, styles.unit, { color: colors.textSecondary }]}>
                {key === 'slippage' || key === 'dip' ? '%' : ''}
              </Text>
            </View>
            {error ? (
              <Text
                accessibilityLiveRegion="polite"
                style={[typography.caption, { color: colors.negative }]}
              >
                {error.params ? t(error.key, error.params) : t(error.key)}
              </Text>
            ) : null}
          </View>
        );
      })}
      {!sameAssumptions(value, DEFAULT_ASSUMPTIONS) ? (
        <Pressable
          accessibilityRole="button"
          hitSlop={spacing.sm}
          onPress={reset}
          style={{ paddingTop: spacing.sm }}
        >
          <Text style={[typography.body, { color: colors.accent }]}>{t('strategies.reset')}</Text>
        </Pressable>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
  wrap: { flexWrap: 'wrap', justifyContent: 'flex-start' },
  grow: { flex: 1 },
  field: { borderBottomWidth: StyleSheet.hairlineWidth },
  input: { width: 80, textAlign: 'right', borderWidth: 1, fontVariant: ['tabular-nums'] },
  unit: { width: 12 },
});
