import Ionicons from '@expo/vector-icons/Ionicons';
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { ErrorRow } from '@/components/ErrorRow';
import { StatGrid } from '@/components/StatGrid';
import { fundamentalsErrorKey } from '@/features/fundamentals/format';
import { formatPrice } from '@/features/market/format';
import { formatMultiple, peerErrorKey, peerSymbol } from '@/features/valuation/format';
import { MAX_PEERS, usePeerList, usePeers } from '@/hooks/useValuation';
import { useTheme } from '@/theme';

/** Peer companies chosen by the user, their multiples, and the value they imply. */
export function PeerComparison({ symbol, currency }: { symbol: string; currency: string }) {
  const { t, i18n } = useTranslation();
  const { colors, radius, spacing, typography } = useTheme();
  const { peers, add, remove } = usePeerList(symbol);
  const comparison = usePeers(symbol, peers);
  const [text, setText] = useState('');
  const typed = useRef(''); // read on submit, which can fire before a re-render
  const [invalid, setInvalid] = useState(false);
  const locale = i18n.language;
  const x = (v: string | null) => (v === null ? '—' : formatMultiple(v, locale));
  const money = (v: string | null) => (v === null ? null : formatPrice(v, currency, locale));

  const submit = () => {
    const peer = peerSymbol(typed.current);
    setInvalid(peer === null);
    if (peer === null) return;
    add(peer);
    typed.current = '';
    setText('');
  };

  const rows = comparison.data?.peers ?? [];

  return (
    <View style={{ gap: spacing.xs }}>
      <View style={styles.row}>
        <Text
          accessibilityRole="header"
          style={[typography.heading, styles.grow, { color: colors.text }]}
        >
          {t('valuation.peers.title')}
        </Text>
        {comparison.isFetching ? <ActivityIndicator size="small" /> : null}
      </View>

      {peers.length > 0 ? (
        <View style={[styles.row, { paddingVertical: spacing.xs }]}>
          <Text style={[typography.caption, styles.grow, { color: colors.textSecondary }]}>
            {t('valuation.peers.symbol')}
          </Text>
          {[t('valuation.multiples.pe'), t('valuation.multiples.priceToFcf')].map((h) => (
            <Text
              key={h}
              style={[typography.caption, styles.number, { color: colors.textSecondary }]}
            >
              {h}
            </Text>
          ))}
          <View style={styles.icon} />
        </View>
      ) : null}

      {peers.map((peer) => {
        const row = rows.find((r) => r.symbol === peer);
        const failed = row?.error ? t(peerErrorKey(row.error)) : null;
        return (
          <View
            key={peer}
            style={[
              styles.row,
              { paddingVertical: spacing.sm, borderColor: colors.border },
              styles.line,
            ]}
          >
            <Text style={[typography.caption, styles.symbol, { color: colors.text }]}>{peer}</Text>
            {failed ? (
              <Text style={[typography.caption, styles.grow, { color: colors.negative }]}>
                {failed}
              </Text>
            ) : (
              <>
                <Text
                  style={[typography.caption, styles.grow, { color: colors.textSecondary }]}
                  numberOfLines={1}
                >
                  {row?.name ?? ''}
                </Text>
                <Text
                  accessibilityLabel={`${t('valuation.multiples.pe')} ${x(row?.pe ?? null)}`}
                  style={[typography.caption, styles.number, { color: colors.text }]}
                >
                  {x(row?.pe ?? null)}
                </Text>
                <Text
                  accessibilityLabel={`${t('valuation.multiples.priceToFcf')} ${x(row?.price_to_fcf ?? null)}`}
                  style={[typography.caption, styles.number, { color: colors.text }]}
                >
                  {x(row?.price_to_fcf ?? null)}
                </Text>
              </>
            )}
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={t('valuation.peers.remove', { symbol: peer })}
              hitSlop={spacing.sm}
              onPress={() => remove(peer)}
            >
              <Ionicons name="close" size={16} color={colors.textSecondary} />
            </Pressable>
          </View>
        );
      })}

      {comparison.isError ? (
        <ErrorRow
          message={t(fundamentalsErrorKey(comparison.error))}
          onRetry={() => void comparison.refetch()}
          retrying={comparison.isFetching}
        />
      ) : null}

      {peers.length < MAX_PEERS ? (
        <TextInput
          accessibilityLabel={t('valuation.peers.add')}
          autoCapitalize="characters"
          autoCorrect={false}
          onChangeText={(v) => {
            typed.current = v;
            setText(v);
            setInvalid(false);
          }}
          onSubmitEditing={submit}
          placeholder={t('valuation.peers.add')}
          placeholderTextColor={colors.textSecondary}
          returnKeyType="done"
          value={text}
          style={[
            typography.caption,
            {
              backgroundColor: colors.surface,
              borderRadius: radius.sm,
              color: colors.text,
              paddingHorizontal: spacing.sm,
              paddingVertical: spacing.sm,
              marginTop: spacing.xs,
            },
          ]}
        />
      ) : null}
      {invalid ? (
        <Text
          accessibilityLiveRegion="polite"
          style={[typography.caption, { color: colors.negative }]}
        >
          {t('valuation.peers.invalid')}
        </Text>
      ) : null}

      {comparison.data && rows.some((r) => r.pe !== null || r.price_to_fcf !== null) ? (
        <StatGrid
          stats={[
            {
              label: t('valuation.peers.medianPe'),
              value: comparison.data.pe.median ? x(comparison.data.pe.median) : null,
            },
            {
              label: t('valuation.peers.atPe'),
              value: money(comparison.data.pe.implied_per_share),
            },
            {
              label: t('valuation.peers.medianPriceToFcf'),
              value: comparison.data.price_to_fcf.median
                ? x(comparison.data.price_to_fcf.median)
                : null,
            },
            {
              label: t('valuation.peers.atPriceToFcf'),
              value: money(comparison.data.price_to_fcf.implied_per_share),
            },
          ]}
        />
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  line: { borderBottomWidth: StyleSheet.hairlineWidth },
  grow: { flex: 1 },
  symbol: { width: 56, fontWeight: '600' },
  number: { width: 56, textAlign: 'right', fontVariant: ['tabular-nums'] },
  icon: { width: 16 },
});
