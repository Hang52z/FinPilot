import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { Change } from '@/components/Change';
import { DataTable } from '@/components/DataTable';
import { ErrorRow } from '@/components/ErrorRow';
import { PeerComparison } from '@/components/PeerComparison';
import { StatGrid } from '@/components/StatGrid';
import {
  fundamentalsErrorKey,
  fundamentalsSource,
  isCompanyNotFound,
} from '@/features/fundamentals/format';
import { formatMarketDate, formatPrice } from '@/features/market/format';
import {
  isYears,
  sameAssumptions,
  toDraft,
  validate,
  type Draft,
  type FieldError,
} from '@/features/valuation/assumptions';
import { formatMultiple, formatRate, isEmpty, UNAVAILABLE } from '@/features/valuation/format';
import { useValuation } from '@/hooks/useValuation';
import type { TranslationKey } from '@/i18n';
import {
  ASSUMPTION_KEYS,
  type AssumptionKey,
  type Assumptions,
  type Valuation as Data,
} from '@/services/valuation';
import { useTheme } from '@/theme';

const FIELD_LABELS: Record<AssumptionKey, TranslationKey> = {
  growth: 'valuation.assumptions.growth',
  high_growth_years: 'valuation.assumptions.highGrowthYears',
  fade_years: 'valuation.assumptions.fadeYears',
  discount_rate: 'valuation.assumptions.discountRate',
  terminal_growth: 'valuation.assumptions.terminalGrowth',
};

/** DCF scenarios with editable assumptions, sensitivity, reverse DCF, multiples and peers. */
export function Valuation({ symbol, enabled }: { symbol: string; enabled: boolean }) {
  const { t, i18n } = useTranslation();
  const { colors, spacing, typography } = useTheme();
  const [applied, setApplied] = useState<Assumptions | null>(null);
  const valuation = useValuation(symbol, applied, enabled);
  const data = valuation.data;
  const locale = i18n.language;

  // Funds and companies without the figures a valuation needs have no section.
  if (!enabled || isCompanyNotFound(valuation.error) || (data && isEmpty(data))) return null;

  const currency = data?.currency ?? 'USD';
  const price = (v: string | null) => (v === null ? null : formatPrice(v, currency, locale));
  const rate = (v: string | null) => (v === null ? null : formatRate(v, locale));

  return (
    <View style={{ gap: spacing.md }}>
      <View style={styles.header}>
        <Text accessibilityRole="header" style={[typography.heading, { color: colors.text }]}>
          {t('valuation.title')}
        </Text>
        {valuation.isPlaceholderData ? <ActivityIndicator size="small" /> : null}
      </View>

      {valuation.isError ? (
        <ErrorRow
          message={t(fundamentalsErrorKey(valuation.error))}
          onRetry={() => void valuation.refetch()}
          retrying={valuation.isFetching}
        />
      ) : null}
      {valuation.isPending ? <ActivityIndicator /> : null}

      {data ? (
        <>
          {data.dcf ? (
            <Scenarios data={data} />
          ) : data.unavailable ? (
            <Text style={[typography.body, { color: colors.textSecondary }]}>
              {t(UNAVAILABLE[data.unavailable])}
            </Text>
          ) : null}

          {data.dcf ? (
            <AssumptionsForm
              key={JSON.stringify(data.assumptions)}
              data={data}
              onApply={(a) => setApplied(sameAssumptions(a, data.defaults) ? null : a)}
            />
          ) : null}

          {data.sensitivity ? (
            <Section title={t('valuation.sensitivity')}>
              <DataTable
                columns={[
                  t('valuation.sensitivityCorner'),
                  ...data.sensitivity.discount_rates.map((r) => formatRate(r, locale)),
                ]}
                rows={data.sensitivity.terminal_growths.map((g, i) => ({
                  label: formatRate(g, locale),
                  cells: (data.sensitivity?.per_share[i] ?? []).map(price),
                }))}
                highlight={[2, 2]}
              />
            </Section>
          ) : null}

          <Section title={t('valuation.reverse.title')}>
            <StatGrid
              stats={[
                {
                  label: t('valuation.reverse.implied'),
                  value: rate(data.reverse_dcf.implied_growth),
                },
                {
                  label: t('valuation.reverse.revenue3y'),
                  value: rate(data.reverse_dcf.revenue_cagr_3y),
                },
                {
                  label: t('valuation.reverse.revenue5y'),
                  value: rate(data.reverse_dcf.revenue_cagr_5y),
                },
                { label: t('valuation.reverse.fcf3y'), value: rate(data.reverse_dcf.fcf_cagr_3y) },
              ]}
            />
          </Section>

          <Multiples data={data} />

          <PeerComparison symbol={symbol} currency={data.currency} />

          <Text style={[typography.caption, { color: colors.textSecondary }]}>
            {data.base_cash_flow
              ? t('valuation.source', {
                  basis: t(
                    data.base_cash_flow.basis === 'ttm' ? 'valuation.ttm' : 'valuation.fiscalYear',
                  ),
                  end: formatMarketDate(data.base_cash_flow.end, locale),
                  computed: new Intl.DateTimeFormat(locale, {
                    dateStyle: 'medium',
                    timeStyle: 'short',
                  }).format(new Date(data.computed_at)),
                  source: fundamentalsSource(data.source),
                })
              : null}
            {data.base_cash_flow ? '\n' : null}
            {t('valuation.notTarget')}
          </Text>
        </>
      ) : null}
    </View>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  const { colors, spacing, typography } = useTheme();
  return (
    <View style={{ gap: spacing.xs }}>
      <Text accessibilityRole="header" style={[typography.heading, { color: colors.text }]}>
        {title}
      </Text>
      {children}
    </View>
  );
}

function Scenarios({ data }: { data: Data }) {
  const { t, i18n } = useTranslation();
  const { colors, spacing, typography } = useTheme();
  return (
    <View style={[styles.scenarios, { gap: spacing.md }]}>
      {data.scenarios.map((s) => {
        const value = formatPrice(s.per_share, data.currency, i18n.language);
        const growth = t('valuation.scenarioGrowth', {
          growth: formatRate(s.growth, i18n.language),
        });
        const name = t(`valuation.scenarios.${s.name}`);
        return (
          <View
            key={s.name}
            accessible
            accessibilityLabel={`${name} ${value} ${growth}`}
            style={styles.scenario}
          >
            <Text style={[typography.caption, { color: colors.textSecondary }]}>{name}</Text>
            <Text
              style={[
                typography.heading,
                styles.numbers,
                { color: colors.text },
                s.name === 'base' && styles.strong,
              ]}
            >
              {value}
            </Text>
            <Change pct={s.upside === null ? null : Number(s.upside)} style={typography.caption} />
            <Text style={[typography.caption, { color: colors.textSecondary }]}>{growth}</Text>
          </View>
        );
      })}
    </View>
  );
}

function AssumptionsForm({ data, onApply }: { data: Data; onApply: (a: Assumptions) => void }) {
  const { t } = useTranslation();
  const { colors, radius, spacing, typography } = useTheme();
  const [draft, setDraft] = useState<Draft>(() => toDraft(data.assumptions));
  const [errors, setErrors] = useState<Partial<Record<AssumptionKey, FieldError>>>({});
  const changed = !sameAssumptions(data.assumptions, data.defaults);

  // Submit can fire in the same tick as the last keystroke, before a re-render: read the ref.
  const latest = useRef(draft);
  const edit = (key: AssumptionKey, text: string) => {
    latest.current = { ...latest.current, [key]: text };
    setDraft(latest.current);
  };

  const apply = () => {
    const result = validate(latest.current, data.limits);
    setErrors(result.errors);
    if (result.assumptions && !sameAssumptions(result.assumptions, data.assumptions)) {
      onApply(result.assumptions);
    }
  };

  return (
    <View style={{ gap: spacing.xs }}>
      <View style={styles.header}>
        <Text accessibilityRole="header" style={[typography.heading, { color: colors.text }]}>
          {t('valuation.assumptions.title')}
        </Text>
        {changed ? (
          <Pressable
            accessibilityRole="button"
            hitSlop={spacing.sm}
            onPress={() => onApply(data.defaults)}
          >
            <Text style={[typography.body, { color: colors.accent }]}>{t('valuation.reset')}</Text>
          </Pressable>
        ) : null}
      </View>
      {ASSUMPTION_KEYS.map((key) => {
        const label = t(FIELD_LABELS[key]);
        const error = errors[key];
        return (
          <View
            key={key}
            style={{ paddingVertical: spacing.xs, borderColor: colors.border, ...styles.field }}
          >
            <View style={styles.fieldRow}>
              <Text style={[typography.caption, styles.label, { color: colors.textSecondary }]}>
                {label}
              </Text>
              <TextInput
                accessibilityLabel={label}
                inputMode={isYears(key) ? 'numeric' : 'decimal'}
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
                {isYears(key) ? '' : '%'}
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
    </View>
  );
}

function Multiples({ data }: { data: Data }) {
  const { t, i18n } = useTranslation();
  const locale = i18n.language;
  const years = data.relative.years;
  if (years.length === 0) return null;
  const x = (v: string | null) => (v === null ? null : formatMultiple(v, locale));
  const row = (label: string, m: Data['relative']['pe']) => ({
    label,
    cells: [
      x(m.current),
      x(m.median),
      m.low !== null && m.high !== null ? `${x(m.low)}–${x(m.high)}` : null,
      m.implied_per_share === null ? null : formatPrice(m.implied_per_share, data.currency, locale),
    ],
  });
  return (
    <Section title={t('valuation.multiples.title')}>
      <DataTable
        columns={[
          t('valuation.multiples.years', {
            from: years[0].fiscal_year,
            to: years[years.length - 1].fiscal_year,
          }),
          t('valuation.multiples.current'),
          t('valuation.multiples.median'),
          t('valuation.multiples.range'),
          t('valuation.multiples.atMedian'),
        ]}
        rows={[
          row(t('valuation.multiples.pe'), data.relative.pe),
          row(t('valuation.multiples.priceToFcf'), data.relative.price_to_fcf),
        ]}
      />
    </Section>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  scenarios: { flexDirection: 'row' },
  scenario: { flex: 1, gap: 2 },
  numbers: { fontVariant: ['tabular-nums'] },
  strong: { fontWeight: '700' },
  field: { borderBottomWidth: StyleSheet.hairlineWidth },
  fieldRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  label: { flex: 1 },
  input: { width: 72, textAlign: 'right', borderWidth: 1, fontVariant: ['tabular-nums'] },
  unit: { width: 14 },
});
