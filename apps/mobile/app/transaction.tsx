import { Stack, router, useLocalSearchParams } from 'expo-router';
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';

import { Segmented } from '@/components/Segmented';
import { errorKey } from '@/features/market/format';
import {
  draftFrom,
  emptyDraft,
  isTrade,
  newRequestId,
  saveErrorKey,
  todayInNewYork,
  validateTransaction,
  type Draft,
  type DraftErrors,
  type DraftField,
} from '@/features/portfolio/transaction';
import type { TranslationKey } from '@/i18n';
import { useDebounced, useStock } from '@/hooks/useMarket';
import { useDeleteTransaction, useSaveTransaction, useTransactions } from '@/hooks/usePortfolio';
import { ApiError } from '@/services/api';
import { KINDS, type Transaction } from '@/services/portfolio';
import { contentColumn, useTheme } from '@/theme';

export default function TransactionScreen() {
  const { t } = useTranslation();
  const { id } = useLocalSearchParams<{ id?: string }>();
  const transactions = useTransactions();
  const base = transactions.data?.base_currency;
  const editing = id ? transactions.data?.transactions.find((x) => String(x.id) === id) : undefined;

  return (
    <>
      <Stack.Screen options={{ title: t(id ? 'transaction.edit' : 'transaction.new') }} />
      {transactions.isError ? (
        <Message text={t(errorKey(transactions.error))} />
      ) : !base ? (
        <ActivityIndicator style={{ marginTop: 24 }} />
      ) : id && !editing ? (
        <Message text={t('transaction.errors.notFound')} />
      ) : (
        <Form key={id ?? 'new'} base={base} editing={editing} />
      )}
    </>
  );
}

function Message({ text }: { text: string }) {
  const { colors, spacing, typography } = useTheme();
  return (
    <Text
      accessibilityRole="alert"
      style={[typography.body, { color: colors.negative, padding: spacing.md }]}
    >
      {text}
    </Text>
  );
}

function Form({ base, editing }: { base: string; editing?: Transaction }) {
  const { t } = useTranslation();
  const { colors, radius, spacing, typography } = useTheme();
  const today = todayInNewYork();
  const [draft, setDraft] = useState<Draft>(() =>
    editing ? draftFrom(editing, base) : emptyDraft(today),
  );
  // Submit can fire in the same tick as the last keystroke, before a re-render: read the ref.
  const latest = useRef(draft);
  const [requestId] = useState(newRequestId);
  const [errors, setErrors] = useState<DraftErrors>({});
  const [confirming, setConfirming] = useState(false);
  const save = useSaveTransaction();
  const remove = useDeleteTransaction();

  const trade = isTrade(draft.kind);
  const symbol = useDebounced(draft.symbol.trim().toUpperCase());
  const stock = useStock(symbol, trade && /^[A-Z][A-Z0-9.-]{0,9}$/.test(symbol));
  const currency =
    stock.data?.currency ?? (editing?.symbol === symbol ? editing?.currency : undefined);
  const serverCode = save.error instanceof ApiError ? save.error.code : null;
  const needsFx =
    trade && ((currency !== undefined && currency !== base) || serverCode === 'fx_rate_required');
  const notFound = stock.error instanceof ApiError && stock.error.code === 'symbol_not_found';

  const edit = (patch: Partial<Draft>) => {
    latest.current = { ...latest.current, ...patch };
    setDraft(latest.current);
  };
  const submit = () => {
    const result = validateTransaction(latest.current, needsFx, todayInNewYork());
    setErrors(result.errors);
    if (!result.body || save.isPending) return;
    save.mutate(
      { id: editing?.id, body: result.body, requestId },
      { onSuccess: () => router.back() },
    );
  };
  const del = () => {
    if (!editing) return;
    if (!confirming) {
      setConfirming(true);
      return;
    }
    remove.mutate(editing.id, { onSuccess: () => router.back() });
  };

  const field = (key: DraftField, label: string, note?: string | null, error?: TranslationKey) => {
    const message = errors[key] ?? error;
    return (
      <View
        key={key}
        style={[styles.field, { paddingVertical: spacing.sm, borderColor: colors.border }]}
      >
        <View style={styles.row}>
          <Text style={[typography.body, styles.grow, { color: colors.textSecondary }]}>
            {label}
          </Text>
          <TextInput
            accessibilityLabel={label}
            autoCapitalize={key === 'symbol' ? 'characters' : 'none'}
            autoCorrect={false}
            inputMode={key === 'symbol' ? 'text' : key === 'date' ? 'numeric' : 'decimal'}
            onChangeText={(text) => edit({ [key]: text })}
            onSubmitEditing={submit}
            returnKeyType="done"
            value={draft[key]}
            style={[
              typography.body,
              styles.input,
              {
                backgroundColor: colors.surface,
                borderRadius: radius.sm,
                color: colors.text,
                paddingHorizontal: spacing.sm,
                paddingVertical: spacing.xs + 2,
                borderColor: message ? colors.negative : 'transparent',
              },
            ]}
          />
        </View>
        {note ? (
          <Text style={[typography.caption, styles.note, { color: colors.textSecondary }]}>
            {note}
          </Text>
        ) : null}
        {message ? (
          <Text
            accessibilityLiveRegion="polite"
            style={[typography.caption, styles.note, { color: colors.negative }]}
          >
            {t(message)}
          </Text>
        ) : null}
      </View>
    );
  };

  const failure = save.error ?? remove.error;
  return (
    <ScrollView
      style={{ backgroundColor: colors.background }}
      contentContainerStyle={[contentColumn, { padding: spacing.md, gap: spacing.md }]}
      keyboardShouldPersistTaps="handled"
    >
      <Segmented
        options={KINDS}
        value={draft.kind}
        onChange={(kind) => edit({ kind })}
        label={(k) => t(`portfolio.kinds.${k}`)}
      />
      <View>
        {field('date', t('transaction.date'))}
        {trade ? (
          <>
            {field(
              'symbol',
              t('transaction.symbol'),
              stock.data?.name,
              notFound ? 'errors.symbolNotFound' : undefined,
            )}
            {field('quantity', t('transaction.quantity'))}
            {field(
              'price',
              currency ? `${t('transaction.price')} (${currency})` : t('transaction.price'),
            )}
            {field(
              'fee',
              currency ? `${t('transaction.fee')} (${currency})` : t('transaction.fee'),
            )}
            {needsFx
              ? field('fxRate', t('transaction.fxRate', { base, currency: currency ?? '' }))
              : null}
          </>
        ) : (
          field('amount', `${t('transaction.amount')} (${base})`)
        )}
      </View>

      {failure ? (
        <Text accessibilityRole="alert" style={[typography.body, { color: colors.negative }]}>
          {t(saveErrorKey(failure))}
        </Text>
      ) : null}

      <Pressable
        accessibilityRole="button"
        accessibilityState={{ disabled: save.isPending, busy: save.isPending }}
        disabled={save.isPending}
        onPress={submit}
        style={[styles.button, { backgroundColor: colors.accent, borderRadius: radius.md }]}
      >
        {save.isPending ? (
          <ActivityIndicator color={colors.background} />
        ) : (
          <Text style={[typography.heading, { color: colors.background }]}>
            {t('transaction.save')}
          </Text>
        )}
      </Pressable>
      {editing ? (
        <Pressable
          accessibilityRole="button"
          disabled={remove.isPending}
          hitSlop={spacing.sm}
          onPress={del}
          style={styles.center}
        >
          <Text style={[typography.body, { color: colors.negative }]}>
            {t(confirming ? 'transaction.confirmDelete' : 'transaction.delete')}
          </Text>
        </Pressable>
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 12 },
  grow: { flex: 1 },
  field: { borderBottomWidth: StyleSheet.hairlineWidth },
  input: { width: 160, textAlign: 'right', borderWidth: 1, fontVariant: ['tabular-nums'] },
  note: { textAlign: 'right' },
  button: { alignItems: 'center', justifyContent: 'center', minHeight: 48 },
  center: { alignItems: 'center' },
});
