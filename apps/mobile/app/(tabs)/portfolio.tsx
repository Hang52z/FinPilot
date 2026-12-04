import { Link, router } from 'expo-router';
import { useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';

import { Change } from '@/components/Change';
import { ErrorRow } from '@/components/ErrorRow';
import { Segmented } from '@/components/Segmented';
import { ServerStatus } from '@/components/ServerStatus';
import { StatGrid } from '@/components/StatGrid';
import { formatPercent, formatRatio } from '@/features/fundamentals/format';
import { errorKey, formatMarketDate, formatPrice, sourceName } from '@/features/market/format';
import { formatQuantity, formatSignedMoney } from '@/features/portfolio/format';
import { todayInNewYork } from '@/features/portfolio/transaction';
import { useBaseCurrency, useFxRate, usePortfolio, useTransactions } from '@/hooks/usePortfolio';
import {
  BASE_CURRENCIES,
  type Holding,
  type Portfolio,
  type Transaction,
} from '@/services/portfolio';
import { contentColumn, useLayout, useTheme } from '@/theme';

const RATE = /^\d+(\.\d{1,8})?$/;

export default function PortfolioScreen() {
  const { t, i18n } = useTranslation();
  const { colors, spacing } = useTheme();
  const { wide } = useLayout();
  const portfolio = usePortfolio();
  const transactions = useTransactions();
  const data = portfolio.data;
  const refresh = () => void Promise.all([portfolio.refetch(), transactions.refetch()]);

  return (
    <ScrollView
      style={{ backgroundColor: colors.background }}
      contentContainerStyle={[
        contentColumn,
        { padding: spacing.md, paddingTop: wide ? spacing.lg : spacing.md, gap: spacing.lg },
      ]}
      refreshControl={<RefreshControl refreshing={portfolio.isRefetching} onRefresh={refresh} />}
    >
      <ServerStatus />
      {/* A network failure is already reported once by ServerStatus. */}
      {portfolio.isError && errorKey(portfolio.error) !== 'errors.serverUnreachable' ? (
        <ErrorRow
          message={t(errorKey(portfolio.error))}
          onRetry={refresh}
          retrying={portfolio.isFetching}
        />
      ) : null}
      {portfolio.isPending && !portfolio.isError ? <ActivityIndicator /> : null}

      {data && data.transactions === 0 ? <Empty data={data} /> : null}
      {data && data.transactions > 0 ? (
        <>
          <Summary data={data} />
          <FxRates data={data} />
          <Holdings data={data} />
          <RiskSection data={data} />
          <Transactions base={data.base_currency} items={transactions.data?.transactions ?? []} />
          {data.prices_as_of ? (
            <Caption>
              {t('market.dailyClose', {
                date: formatMarketDate(data.prices_as_of, i18n.language),
                source: sourceName(data.source),
              })}
            </Caption>
          ) : null}
        </>
      ) : null}
    </ScrollView>
  );
}

function Caption({ children }: { children: ReactNode }) {
  const { colors, typography } = useTheme();
  return <Text style={[typography.caption, { color: colors.textSecondary }]}>{children}</Text>;
}

function SectionHeader({ title, right }: { title: string; right?: ReactNode }) {
  const { colors, typography } = useTheme();
  return (
    <View style={styles.row}>
      <Text accessibilityRole="header" style={[typography.heading, { color: colors.text }]}>
        {title}
      </Text>
      {right}
    </View>
  );
}

function AddButton() {
  const { t } = useTranslation();
  const { colors, spacing, typography } = useTheme();
  return (
    <Pressable
      accessibilityRole="button"
      hitSlop={spacing.sm}
      onPress={() => router.push('/transaction')}
    >
      <Text style={[typography.body, { color: colors.accent }]}>{t('portfolio.add')}</Text>
    </Pressable>
  );
}

function Empty({ data }: { data: Portfolio }) {
  const { t } = useTranslation();
  const { colors, spacing, typography } = useTheme();
  const base = useBaseCurrency();
  const currencies = BASE_CURRENCIES.includes(data.base_currency as never)
    ? BASE_CURRENCIES
    : [data.base_currency, ...BASE_CURRENCIES];

  return (
    <View style={[styles.empty, { gap: spacing.md }]}>
      <Text style={[typography.body, { color: colors.textSecondary }]}>{t('portfolio.empty')}</Text>
      <View style={{ alignItems: 'center', gap: spacing.sm }}>
        <Caption>{t('portfolio.baseCurrency')}</Caption>
        <Segmented
          options={currencies}
          value={data.base_currency}
          onChange={(c) => base.mutate(c)}
          label={(c) => c}
        />
      </View>
      {base.isError ? (
        <Text accessibilityRole="alert" style={[typography.caption, { color: colors.negative }]}>
          {t(errorKey(base.error))}
        </Text>
      ) : null}
      <AddButton />
    </View>
  );
}

function Summary({ data }: { data: Portfolio }) {
  const { t, i18n } = useTranslation();
  const { colors, typography } = useTheme();
  const locale = i18n.language;
  const base = data.base_currency;
  const totals = data.totals;
  const money = (v: string | null) => (v === null ? null : formatPrice(v, base, locale));
  const signed = (v: string | null) => (v === null ? null : formatSignedMoney(v, base, locale));

  return (
    <View>
      <Caption>{t('portfolio.totalValue')}</Caption>
      <View style={styles.priceRow}>
        <Text style={[typography.title, styles.numbers, { color: colors.text }]}>
          {money(totals.total_value) ?? '—'}
        </Text>
        <Change
          pct={totals.gain_pct === null ? null : Number(totals.gain_pct)}
          style={typography.body}
        />
      </View>
      <StatGrid
        stats={[
          { label: t('portfolio.holdingsValue'), value: money(totals.holdings_value) },
          { label: t('portfolio.cash'), value: money(totals.cash) },
          { label: t('portfolio.cost'), value: money(totals.cost) },
          { label: t('portfolio.gain'), value: signed(totals.gain) },
          { label: t('portfolio.realized'), value: signed(totals.realized) },
          { label: t('portfolio.deposited'), value: money(totals.deposited) },
        ]}
      />
    </View>
  );
}

function FxRates({ data }: { data: Portfolio }) {
  const { t } = useTranslation();
  const currencies = [...new Set([...data.fx_missing, ...data.fx_rates.map((r) => r.currency)])];
  if (currencies.length === 0) return null;
  return (
    <View>
      <SectionHeader title={t('portfolio.fx.title')} />
      {currencies.map((c) => (
        <FxRow key={c} currency={c} data={data} />
      ))}
    </View>
  );
}

function FxRow({ currency, data }: { currency: string; data: Portfolio }) {
  const { t, i18n } = useTranslation();
  const { colors, radius, spacing, typography } = useTheme();
  const saved = data.fx_rates.find((r) => r.currency === currency);
  const [text, setText] = useState(saved?.rate ?? '');
  const [invalid, setInvalid] = useState(false);
  const mutation = useFxRate();
  const label = t('portfolio.fx.pair', { base: data.base_currency, currency });

  const save = () => {
    const rate = text.trim();
    const valid = RATE.test(rate) && Number(rate) > 0;
    setInvalid(!valid);
    if (valid && Number(rate) !== Number(saved?.rate)) {
      mutation.mutate({ currency, rate, asOf: todayInNewYork() });
    }
  };

  return (
    <View style={[styles.field, { paddingVertical: spacing.sm, borderColor: colors.border }]}>
      <View style={styles.row}>
        <View style={styles.grow}>
          <Text style={[typography.body, { color: colors.text }]}>{label}</Text>
          <Caption>
            {saved
              ? t('portfolio.fx.asOf', { date: formatMarketDate(saved.as_of, i18n.language) })
              : t('portfolio.fx.missing', { currency, base: data.base_currency })}
          </Caption>
        </View>
        <TextInput
          accessibilityLabel={label}
          inputMode="decimal"
          onBlur={save}
          onChangeText={setText}
          onSubmitEditing={save}
          returnKeyType="done"
          selectTextOnFocus
          value={text}
          style={[
            typography.body,
            styles.input,
            {
              backgroundColor: colors.surface,
              borderRadius: radius.sm,
              color: colors.text,
              paddingHorizontal: spacing.sm,
              paddingVertical: spacing.xs + 2,
              borderColor: invalid || mutation.isError ? colors.negative : 'transparent',
            },
          ]}
        />
      </View>
      {invalid || mutation.isError ? (
        <Text accessibilityRole="alert" style={[typography.caption, { color: colors.negative }]}>
          {invalid ? t('transaction.errors.positive') : t(errorKey(mutation.error))}
        </Text>
      ) : null}
    </View>
  );
}

function Holdings({ data }: { data: Portfolio }) {
  const { t } = useTranslation();
  if (data.holdings.length === 0) return null;
  return (
    <View>
      <SectionHeader title={t('portfolio.holdings')} />
      {data.holdings.map((h) => (
        <HoldingRow key={h.symbol} holding={h} base={data.base_currency} />
      ))}
    </View>
  );
}

function HoldingRow({ holding: h, base }: { holding: Holding; base: string }) {
  const { t, i18n } = useTranslation();
  const { colors, spacing, typography } = useTheme();
  const locale = i18n.language;
  // Without a current rate the value shows in the trading currency.
  const value =
    h.value_base !== null
      ? formatPrice(h.value_base, base, locale)
      : h.value !== null
        ? formatPrice(h.value, h.currency, locale)
        : null;

  return (
    <Link href={{ pathname: '/stock/[symbol]', params: { symbol: h.symbol } }} asChild>
      <Pressable
        accessibilityRole="link"
        style={StyleSheet.flatten([
          styles.row,
          styles.field,
          { paddingVertical: spacing.md, borderColor: colors.border },
        ])}
      >
        <View style={styles.grow}>
          <Text style={[typography.heading, { color: colors.text }]}>{h.symbol}</Text>
          <Text numberOfLines={1} style={[typography.caption, { color: colors.textSecondary }]}>
            {t('portfolio.position', {
              quantity: formatQuantity(h.quantity, locale),
              cost: formatPrice(h.average_cost, h.currency, locale),
            })}
          </Text>
        </View>
        <View style={styles.end}>
          <Text style={[typography.body, styles.numbers, { color: colors.text }]}>
            {value ?? t('market.noPrices')}
          </Text>
          <View style={styles.inline}>
            <Change
              pct={h.gain_pct === null ? null : Number(h.gain_pct)}
              style={typography.caption}
            />
            {h.weight !== null ? (
              <Text style={[typography.caption, styles.numbers, { color: colors.textSecondary }]}>
                {t('portfolio.weight', { weight: formatPercent(h.weight, locale) })}
              </Text>
            ) : null}
          </View>
        </View>
      </Pressable>
    </Link>
  );
}

function RiskSection({ data }: { data: Portfolio }) {
  const { t, i18n } = useTranslation();
  const locale = i18n.language;
  if (data.holdings.length === 0) return null;
  const risk = data.risk;
  const pct = (v: string) => formatPercent(v, locale);
  const c = data.concentration;

  return (
    <View>
      <SectionHeader title={t('portfolio.risk.title')} />
      {risk ? (
        <StatGrid
          stats={[
            { label: t('portfolio.risk.volatility'), value: pct(risk.volatility) },
            { label: t('portfolio.risk.maxDrawdown'), value: pct(risk.max_drawdown) },
            {
              label: t('portfolio.risk.var'),
              value: `${pct(risk.var)} · ${formatPrice(risk.var_amount, data.base_currency, locale)}`,
            },
            { label: t('portfolio.risk.cvar'), value: pct(risk.cvar) },
            ...(c
              ? [
                  {
                    label: t('portfolio.risk.largest'),
                    value: `${c.largest_symbol} · ${pct(c.largest)}`,
                  },
                  {
                    label: t('portfolio.risk.effective'),
                    value: formatRatio(c.effective_holdings, locale),
                  },
                ]
              : []),
          ]}
        />
      ) : null}
      <View style={{ marginTop: 8 }}>
        <Caption>
          {risk
            ? t('portfolio.risk.basis', {
                from: formatMarketDate(risk.data_from, locale),
                to: formatMarketDate(risk.data_as_of, locale),
                source: sourceName(data.source),
              })
            : data.risk_unavailable
              ? t(`portfolio.risk.unavailable.${data.risk_unavailable}`)
              : null}
        </Caption>
      </View>
    </View>
  );
}

function Transactions({ base, items }: { base: string; items: Transaction[] }) {
  const { t } = useTranslation();
  return (
    <View>
      <SectionHeader title={t('portfolio.transactions')} right={<AddButton />} />
      {items.map((item) => (
        <TransactionRow key={item.id} item={item} base={base} />
      ))}
    </View>
  );
}

function TransactionRow({ item, base }: { item: Transaction; base: string }) {
  const { t, i18n } = useTranslation();
  const { colors, spacing, typography } = useTheme();
  const locale = i18n.language;
  const kind = t(`portfolio.kinds.${item.kind}`);
  const title = item.symbol ? `${kind} ${item.symbol}` : kind;
  const detail =
    item.quantity && item.price
      ? t('portfolio.trade', {
          quantity: formatQuantity(item.quantity, locale),
          price: formatPrice(item.price, item.currency, locale),
        })
      : null;

  return (
    <Pressable
      accessibilityRole="button"
      onPress={() => router.push({ pathname: '/transaction', params: { id: String(item.id) } })}
      style={[
        styles.row,
        styles.field,
        { paddingVertical: spacing.sm, borderColor: colors.border },
      ]}
    >
      <View style={styles.grow}>
        <Text style={[typography.body, { color: colors.text }]}>{title}</Text>
        <Caption>
          {[formatMarketDate(item.trade_date, locale), detail].filter(Boolean).join(' · ')}
        </Caption>
      </View>
      <Text style={[typography.body, styles.numbers, { color: colors.text }]}>
        {formatSignedMoney(item.cash_change, base, locale)}
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 12 },
  priceRow: { flexDirection: 'row', alignItems: 'baseline', gap: 12, flexWrap: 'wrap' },
  inline: { flexDirection: 'row', gap: 8 },
  grow: { flex: 1 },
  end: { alignItems: 'flex-end' },
  field: { borderBottomWidth: StyleSheet.hairlineWidth },
  input: { width: 110, textAlign: 'right', borderWidth: 1, fontVariant: ['tabular-nums'] },
  numbers: { fontVariant: ['tabular-nums'] },
  empty: { alignItems: 'center', paddingVertical: 48 },
});
