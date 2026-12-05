import Ionicons from '@expo/vector-icons/Ionicons';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  View,
} from 'react-native';

import { ErrorRow } from '@/components/ErrorRow';
import { Screen } from '@/components/Screen';
import { Segmented } from '@/components/Segmented';
import { errorKey, formatMarketDate } from '@/features/market/format';
import { formatThreshold, validateAlert, type AlertErrors } from '@/features/notifications/format';
import { useAlerts, useCreateAlert, useDeleteAlert, useToggleAlert } from '@/hooks/useAlerts';
import type { TranslationKey } from '@/i18n';
import { ALERT_GROUPS, type Alert, type AlertGroup } from '@/services/alerts';
import { ApiError } from '@/services/api';
import type { AlertKind } from '@/services/notifications';
import { useTheme } from '@/theme';

const GROUPS = Object.keys(ALERT_GROUPS) as AlertGroup[];

function saveErrorKey(error: unknown): TranslationKey {
  return error instanceof ApiError && error.code === 'too_many_alerts'
    ? 'alerts.errors.limit'
    : errorKey(error);
}

export default function AlertsScreen() {
  const { t, i18n } = useTranslation();
  const { colors, spacing, radius, typography } = useTheme();
  const alerts = useAlerts();
  const create = useCreateAlert();
  const toggle = useToggleAlert();
  const remove = useDeleteAlert();
  const [group, setGroup] = useState<AlertGroup>('price');
  const [kind, setKind] = useState<AlertKind>('price_above');
  const [symbol, setSymbol] = useState('');
  const [threshold, setThreshold] = useState('');
  const [errors, setErrors] = useState<AlertErrors>({});
  const [confirming, setConfirming] = useState<number | null>(null);

  const label = (a: Alert) =>
    [
      a.symbol ?? t('alerts.portfolio'),
      t(`alerts.kinds.${a.kind}`),
      a.threshold === null ? null : formatThreshold(a.kind, a.threshold, i18n.language),
    ]
      .filter(Boolean)
      .join(' · ');

  const add = () => {
    const { body, errors: found } = validateAlert({ kind, symbol, threshold });
    setErrors(found);
    if (!body) return;
    create.mutate(body, {
      onSuccess: () => {
        setSymbol('');
        setThreshold('');
      },
    });
  };

  const field = [
    typography.body,
    styles.input,
    {
      color: colors.text,
      borderColor: colors.border,
      borderRadius: radius.sm,
      paddingHorizontal: spacing.sm,
      paddingVertical: spacing.xs,
    },
  ];
  const error = (key?: TranslationKey) =>
    key ? <Text style={[typography.caption, { color: colors.negative }]}>{t(key)}</Text> : null;

  return (
    <Screen>
      <ScrollView contentContainerStyle={{ gap: spacing.lg }} keyboardShouldPersistTaps="handled">
        <View style={{ gap: spacing.sm }}>
          <Segmented
            options={GROUPS}
            value={group}
            onChange={(g) => {
              setGroup(g);
              setKind(ALERT_GROUPS[g][0]);
              setErrors({});
            }}
            label={(g) => t(`alerts.groups.${g}`)}
          />
          {ALERT_GROUPS[group].length > 1 ? (
            <Segmented
              options={ALERT_GROUPS[group] as readonly AlertKind[]}
              value={kind}
              onChange={(k) => {
                setKind(k);
                setErrors({});
              }}
              label={(k) => t(`alerts.kinds.${k}`)}
            />
          ) : null}
          <View style={[styles.row, { gap: spacing.sm }]}>
            {kind !== 'concentration' ? (
              <TextInput
                accessibilityLabel={t('alerts.symbol')}
                placeholder={t('alerts.symbol')}
                placeholderTextColor={colors.textSecondary}
                autoCapitalize="characters"
                autoCorrect={false}
                value={symbol}
                onChangeText={setSymbol}
                style={field}
              />
            ) : null}
            {kind !== 'earnings' ? (
              <TextInput
                accessibilityLabel={
                  kind === 'price_above' || kind === 'price_below'
                    ? t('alerts.price')
                    : t('alerts.percent')
                }
                placeholder={
                  kind === 'price_above' || kind === 'price_below'
                    ? t('alerts.price')
                    : t('alerts.percent')
                }
                placeholderTextColor={colors.textSecondary}
                keyboardType="decimal-pad"
                value={threshold}
                onChangeText={setThreshold}
                style={field}
              />
            ) : null}
            <Pressable
              accessibilityRole="button"
              disabled={create.isPending}
              hitSlop={spacing.sm}
              onPress={add}
            >
              <Text style={[typography.body, { color: colors.accent }]}>{t('alerts.add')}</Text>
            </Pressable>
          </View>
          {error(errors.symbol)}
          {error(errors.threshold)}
          {create.isError ? <ErrorRow message={t(saveErrorKey(create.error))} /> : null}
        </View>

        {alerts.isError ? (
          <ErrorRow message={t(errorKey(alerts.error))} onRetry={() => void alerts.refetch()} />
        ) : null}
        {alerts.isPending ? <ActivityIndicator /> : null}
        {alerts.isSuccess && alerts.data.alerts.length === 0 ? (
          <Text style={[typography.body, { color: colors.textSecondary }]}>
            {t('alerts.empty')}
          </Text>
        ) : null}
        <View style={{ backgroundColor: colors.surface, borderRadius: radius.md }}>
          {(alerts.data?.alerts ?? []).map((a, index) => (
            <View
              key={a.id}
              style={[
                styles.row,
                { padding: spacing.md, gap: spacing.md },
                index > 0 && {
                  borderTopWidth: StyleSheet.hairlineWidth,
                  borderColor: colors.border,
                },
              ]}
            >
              <View style={styles.grow}>
                <Text style={[typography.body, { color: colors.text }]}>{label(a)}</Text>
                {a.last_fired_on ? (
                  <Text style={[typography.caption, { color: colors.textSecondary }]}>
                    {t('alerts.lastFired', {
                      date: formatMarketDate(a.last_fired_on, i18n.language),
                    })}
                  </Text>
                ) : null}
              </View>
              <Switch
                accessibilityLabel={t('alerts.enabled', { alert: label(a) })}
                value={a.enabled}
                onValueChange={(enabled) => toggle.mutate({ id: a.id, enabled })}
              />
              {confirming === a.id ? (
                <Pressable
                  accessibilityRole="button"
                  hitSlop={spacing.sm}
                  onPress={() => remove.mutate(a.id, { onSettled: () => setConfirming(null) })}
                >
                  <Text style={[typography.body, { color: colors.negative }]}>
                    {t('alerts.confirmDelete')}
                  </Text>
                </Pressable>
              ) : (
                <Pressable
                  accessibilityLabel={t('alerts.delete')}
                  accessibilityRole="button"
                  hitSlop={spacing.sm}
                  onPress={() => setConfirming(a.id)}
                >
                  <Ionicons name="trash-outline" size={20} color={colors.textSecondary} />
                </Pressable>
              )}
            </View>
          ))}
        </View>
        {toggle.isError || remove.isError ? (
          <ErrorRow message={t(errorKey(toggle.error ?? remove.error))} />
        ) : null}
      </ScrollView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center' },
  grow: { flex: 1 },
  input: { flex: 1, borderWidth: StyleSheet.hairlineWidth },
});
