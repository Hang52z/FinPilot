import Ionicons from '@expo/vector-icons/Ionicons';
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { DataTable } from '@/components/DataTable';
import { ErrorRow } from '@/components/ErrorRow';
import { formatPercent } from '@/features/fundamentals/format';
import { errorKey, formatChangePct, formatPrice } from '@/features/market/format';
import { formatSignedMoney } from '@/features/portfolio/format';
import {
  defaultPlan,
  validatePlan,
  type PlanDraft,
  type PlanErrors,
  type PlanField,
} from '@/features/portfolio/plan';
import { usePortfolio, useScenario } from '@/hooks/usePortfolio';
import type { TranslationKey } from '@/i18n';
import { SCENARIO_STRATEGIES, type Scenario, type ScenarioBody } from '@/services/portfolio';
import { useTheme } from '@/theme';

type Props = { symbol: string; price: string; currency: string };

/** What adding at lower prices does to cost, cash and risk. Never changes the portfolio. */
export function PositionPlan({ symbol, price, currency }: Props) {
  const { t } = useTranslation();
  const { colors, spacing, typography } = useTheme();
  const [open, setOpen] = useState(false);
  const portfolio = usePortfolio(open);
  const settled = portfolio.isSuccess || portfolio.isError;
  const holding = portfolio.data?.holdings.find(
    (h) => h.symbol === symbol && h.currency === currency,
  );

  return (
    <View style={{ gap: spacing.md }}>
      <Pressable
        accessibilityLabel={t('plan.title')}
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        onPress={() => setOpen(!open)}
        style={styles.row}
      >
        <Text style={[typography.heading, { color: colors.text }]}>{t('plan.title')}</Text>
        <Ionicons
          name={open ? 'chevron-up' : 'chevron-down'}
          size={18}
          color={colors.textSecondary}
        />
      </Pressable>
      {open && !settled ? <ActivityIndicator /> : null}
      {open && settled ? (
        <Plan initial={defaultPlan(Number(price), holding)} price={price} currency={currency} />
      ) : null}
    </View>
  );
}

function Plan({
  initial,
  price,
  currency,
}: {
  initial: PlanDraft;
  price: string;
  currency: string;
}) {
  const { t } = useTranslation();
  const { colors, spacing, typography } = useTheme();
  const [body, setBody] = useState<ScenarioBody | null>(() => validatePlan(initial, price).body);
  const query = useScenario(body);

  return (
    <View style={{ gap: spacing.md }}>
      <PlanForm initial={initial} price={price} currency={currency} onApply={setBody} />
      {query.isError ? (
        <ErrorRow
          message={t(errorKey(query.error))}
          onRetry={() => void query.refetch()}
          retrying={query.isFetching}
        />
      ) : null}
      {query.data ? <Results data={query.data} currency={currency} /> : null}
      <Text style={[typography.caption, { color: colors.textSecondary }]}>
        {t('plan.basis', { currency })}
        {'\n'}
        {t('plan.notice')}
      </Text>
    </View>
  );
}

type FormProps = {
  initial: PlanDraft;
  price: string;
  currency: string;
  onApply: (body: ScenarioBody) => void;
};

function PlanForm({ initial, price, currency, onApply }: FormProps) {
  const { t } = useTranslation();
  const [draft, setDraft] = useState(initial);
  const [errors, setErrors] = useState<PlanErrors>({});
  // Submit can fire in the same tick as the last keystroke, before a re-render: read the ref.
  const latest = useRef(draft);

  const apply = () => {
    const result = validatePlan(latest.current, price);
    setErrors(result.errors);
    if (result.body) onApply(result.body);
  };
  const edit = (field: PlanField, value: string) => {
    const current = latest.current;
    const match = /^(price|amount)(\d+)$/.exec(field);
    latest.current = match
      ? {
          ...current,
          targets: current.targets.map((x, i) =>
            i === Number(match[2]) ? { ...x, [match[1]]: value } : x,
          ),
        }
      : { ...current, [field]: value };
    setDraft(latest.current);
  };

  const money = (field: Scalar) => ({
    field,
    label: `${t(`plan.${field}`)} (${currency})`,
    value: draft[field],
  });
  const fields: { field: PlanField; label: string; value: string; unit?: string }[] = [
    money('budget'),
    money('cash'),
    { field: 'shares', label: t('plan.shares'), value: draft.shares },
    money('averageCost'),
    { field: 'maxExposure', label: t('plan.maxExposure'), value: draft.maxExposure, unit: '%' },
    money('minCash'),
    ...draft.targets.flatMap((target, i) => [
      {
        field: `price${i}` as PlanField,
        label: `${t('plan.target', { n: i + 1 })} (${currency})`,
        value: target.price,
      },
      {
        field: `amount${i}` as PlanField,
        label: `${t('plan.amount', { n: i + 1 })} (${currency})`,
        value: target.amount,
      },
    ]),
  ];

  return (
    <View>
      {fields.map((f) => (
        <PlanInput
          key={f.field}
          {...f}
          error={errors[f.field]}
          onChange={(v) => edit(f.field, v)}
          onApply={apply}
        />
      ))}
    </View>
  );
}

type Scalar = Exclude<keyof PlanDraft, 'targets' | 'shares' | 'maxExposure'>;

type InputProps = {
  label: string;
  value: string;
  unit?: string;
  error?: TranslationKey;
  onChange: (value: string) => void;
  onApply: () => void;
};

function PlanInput({ label, value, unit = '', error, onChange, onApply }: InputProps) {
  const { t } = useTranslation();
  const { colors, radius, spacing, typography } = useTheme();
  return (
    <View style={[styles.field, { paddingVertical: spacing.xs, borderColor: colors.border }]}>
      <View style={styles.row}>
        <Text style={[typography.caption, styles.grow, { color: colors.textSecondary }]}>
          {label}
        </Text>
        <TextInput
          accessibilityLabel={label}
          inputMode="decimal"
          onBlur={onApply}
          onChangeText={onChange}
          onSubmitEditing={onApply}
          returnKeyType="done"
          selectTextOnFocus
          value={value}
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
          {unit}
        </Text>
      </View>
      {error ? (
        <Text
          accessibilityLiveRegion="polite"
          style={[typography.caption, { color: colors.negative }]}
        >
          {t(error)}
        </Text>
      ) : null}
    </View>
  );
}

function Results({ data, currency }: { data: Scenario; currency: string }) {
  const { t, i18n } = useTranslation();
  const { colors, typography } = useTheme();
  const locale = i18n.language;
  const money = (v: string | null) => (v === null ? null : formatPrice(v, currency, locale));
  const limits = data.steps.filter((s) => s.limited_by !== null);

  return (
    <>
      <DataTable
        columns={[
          t('plan.columns.target'),
          t('plan.columns.buys'),
          t('plan.columns.averageCost'),
          t('plan.columns.cash'),
          t('plan.columns.exposure'),
        ]}
        rows={data.steps.map((s) => ({
          label: money(s.price) ?? '',
          cells: [
            money(s.invested),
            money(s.after.average_cost),
            money(s.after.cash),
            formatPercent(s.exposure, locale),
          ],
        }))}
      />
      {limits.map((s) => (
        <Text key={s.price} style={[typography.caption, { color: colors.textSecondary }]}>
          {t(`plan.limited.${s.limited_by ?? 'cash'}`, { price: money(s.price) })}
        </Text>
      ))}
      <Text style={[typography.caption, { color: colors.textSecondary }]}>{t('plan.levels')}</Text>
      <DataTable
        columns={['', ...SCENARIO_STRATEGIES.map((s) => t(`plan.strategies.${s}`))]}
        rows={data.levels.map((level) => ({
          label:
            Number(level.change) === 0
              ? (money(level.price) ?? '')
              : `${money(level.price)} ${formatChangePct(Number(level.change))}`,
          cells: SCENARIO_STRATEGIES.map((s) =>
            formatSignedMoney(level.outcomes[s].gain, currency, locale),
          ),
        }))}
      />
    </>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
  grow: { flex: 1 },
  field: { borderBottomWidth: StyleSheet.hairlineWidth },
  input: { width: 96, textAlign: 'right', borderWidth: 1, fontVariant: ['tabular-nums'] },
  unit: { width: 12 },
});
