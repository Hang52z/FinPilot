import { Link } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { ErrorRow } from '@/components/ErrorRow';
import { Markdown } from '@/components/Markdown';
import { ToolCard } from '@/components/ToolCard';
import {
  answerSources,
  chatErrorKey,
  sourceLabel,
  sourceToolKey,
  toolErrorKey,
  toolKey,
} from '@/features/agent/format';
import { formatMarketDate } from '@/features/market/format';
import type { Message, ToolCall } from '@/services/agent';
import { useTheme } from '@/theme';

type Props = {
  text: string;
  tools: ToolCall[];
  unsupported?: string[];
  status?: Message['status'];
  error?: string | null;
  /** While streaming: the tool being called, or true before anything arrives. */
  working?: string | boolean;
  onRetry?: () => void;
};

/** An answer: its text, the data each tool returned, what failed, and where the numbers are from. */
export function Answer({ text, tools, unsupported = [], status, error, working, onRetry }: Props) {
  const { t, i18n } = useTranslation();
  const { colors, spacing, typography } = useTheme();
  const caption = [typography.caption, { color: colors.textSecondary }];
  const sources = answerSources(tools);
  const failedTools = tools.filter((tool) => tool.error !== null);

  return (
    <View style={{ gap: spacing.sm }}>
      {text ? <Markdown text={text} /> : null}
      {working ? (
        <Text accessibilityLiveRegion="polite" style={caption}>
          {typeof working === 'string'
            ? t('agent.using', { tool: t(toolKey(working)) })
            : t('agent.thinking')}
        </Text>
      ) : null}
      {tools.map((tool, i) => (tool.card ? <ToolCard key={i} card={tool.card} /> : null))}
      {failedTools.map((tool, i) => (
        <Text key={i} style={[typography.caption, { color: colors.negative }]}>
          {t('agent.toolFailed', {
            tool: t(toolKey(tool.name)),
            error: t(toolErrorKey(tool.error as string)),
          })}
        </Text>
      ))}
      {unsupported.length > 0 && (
        <Text style={[typography.caption, { color: colors.negative }]}>
          {t('agent.unsupported', { numbers: unsupported.join(', ') })}
        </Text>
      )}
      {sources.length > 0 && (
        <View style={{ gap: spacing.xs }}>
          <Text accessibilityRole="header" style={caption}>
            {t('agent.sources')}
          </Text>
          {sources.map((s, i) => {
            const label = [
              s.symbol,
              t(sourceToolKey(s.tool)),
              sourceLabel(s.source, t('agent.yourRecords')),
              s.as_of ? formatMarketDate(s.as_of, i18n.language) : null,
            ]
              .filter(Boolean)
              .join(' · ');
            return s.symbol ? (
              <Link
                key={i}
                href={{ pathname: '/stock/[symbol]', params: { symbol: s.symbol } }}
                asChild
              >
                <Pressable accessibilityRole="link">
                  <Text style={[typography.caption, { color: colors.accent }]}>{label}</Text>
                </Pressable>
              </Link>
            ) : (
              <Text key={i} style={caption}>
                {label}
              </Text>
            );
          })}
        </View>
      )}
      {status === 'stopped' && <Text style={caption}>{t('agent.stopped')}</Text>}
      {status === 'failed' ? (
        <ErrorRow message={t(chatErrorKey(error ?? 'unknown'))} onRetry={onRetry} />
      ) : onRetry ? (
        <Pressable
          accessibilityRole="button"
          hitSlop={spacing.sm}
          onPress={onRetry}
          style={styles.retry}
        >
          <Text style={[typography.caption, { color: colors.accent }]}>{t('agent.retry')}</Text>
        </Pressable>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({ retry: { alignSelf: 'flex-start' } });
