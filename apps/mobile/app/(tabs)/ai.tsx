import Ionicons from '@expo/vector-icons/Ionicons';
import { router, useLocalSearchParams } from 'expo-router';
import { useRef, useState, type ComponentRef } from 'react';
import { useTranslation } from 'react-i18next';
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';

import { Answer } from '@/components/Answer';
import { ErrorRow } from '@/components/ErrorRow';
import { Screen } from '@/components/Screen';
import { chatErrorKey } from '@/features/agent/format';
import { useChat, useConversation } from '@/hooks/useAgent';
import type { Language, Message } from '@/services/agent';
import { ApiError } from '@/services/api';
import { useTheme } from '@/theme';

const MAX_QUESTION = 4000; // as the API
// The navigation header above the screen, which the keyboard must not cover the input under.
const HEADER_OFFSET = 100;

export default function AIScreen() {
  const { t, i18n } = useTranslation();
  const { colors, spacing, radius, typography } = useTheme();
  const { c } = useLocalSearchParams<{ c?: string }>();
  const id = c ? Number(c) : null;
  const conversation = useConversation(id);
  const chat = useChat(id, (started) => router.setParams({ c: String(started) }));
  const [draft, setDraft] = useState('');
  const [error, setError] = useState<string | null>(null);
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);
  const language: Language = i18n.language === 'zh' ? 'zh' : 'en';
  const live = chat.live;

  let messages: Message[] = id === null ? [] : (conversation.data?.messages ?? []);
  // A retry replaces the last answer; a question already stored is not shown twice.
  if (live && live.question === null && messages.at(-1)?.role === 'assistant') {
    messages = messages.slice(0, -1);
  }
  const liveQuestion =
    live?.question && !messages.some((m) => m.id === live.questionId) ? live.question : null;
  const lastAnswer = messages.findLast((m) => m.role === 'assistant');

  const send = async () => {
    const text = draft.trim();
    if (!text || chat.busy) return;
    setDraft('');
    setError(null);
    const outcome = await chat.send(text, language);
    if (!outcome.ok) {
      setError(outcome.code);
      if (!outcome.started) setDraft(text); // nothing was stored: keep the question
    }
  };

  const retry = async () => {
    setError(null);
    const outcome = await chat.retry(language);
    if (!outcome.ok) setError(outcome.code);
  };

  const iconButton = (
    label: string,
    icon: 'time-outline' | 'create-outline',
    onPress: () => void,
  ) => (
    <Pressable
      accessibilityLabel={label}
      accessibilityRole="button"
      disabled={chat.busy}
      hitSlop={spacing.sm}
      onPress={onPress}
      style={{ opacity: chat.busy ? 0.4 : 1 }}
    >
      <Ionicons name={icon} size={22} color={colors.text} />
    </Pressable>
  );

  return (
    <Screen>
      <KeyboardAvoidingView
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
        keyboardVerticalOffset={Platform.OS === 'ios' ? HEADER_OFFSET : 0}
        style={styles.fill}
      >
        <View style={[styles.bar, { gap: spacing.md, marginBottom: spacing.sm }]}>
          <Text numberOfLines={1} style={[typography.heading, styles.fill, { color: colors.text }]}>
            {id !== null ? (conversation.data?.title ?? '') : ''}
          </Text>
          {iconButton(t('agent.history'), 'time-outline', () => router.push('/conversations'))}
          {iconButton(t('agent.newChat'), 'create-outline', () => {
            setError(null);
            router.setParams({ c: '' });
          })}
        </View>

        <ScrollView
          ref={scroll}
          style={styles.fill}
          contentContainerStyle={{ gap: spacing.lg, paddingBottom: spacing.md }}
          onContentSizeChange={() => scroll.current?.scrollToEnd({ animated: true })}
          keyboardShouldPersistTaps="handled"
        >
          {conversation.isError && id !== null ? (
            <ErrorRow
              message={t(
                chatErrorKey(conversation.error instanceof ApiError ? conversation.error.code : ''),
              )}
              onRetry={() => void conversation.refetch()}
            />
          ) : null}
          {conversation.isPending && id !== null && !live ? <ActivityIndicator /> : null}
          {messages.map((m) =>
            m.role === 'user' ? (
              <Question key={m.id} text={m.content} />
            ) : (
              <Answer
                key={m.id}
                text={m.content}
                tools={m.tools}
                unsupported={m.unsupported}
                status={m.status}
                error={m.error}
                onRetry={!live && m === lastAnswer ? () => void retry() : undefined}
              />
            ),
          )}
          {liveQuestion ? <Question text={liveQuestion} /> : null}
          {live ? (
            <Answer text={live.text} tools={live.tools} working={live.tool ?? !live.text} />
          ) : null}
          {error ? <ErrorRow message={t(chatErrorKey(error))} /> : null}
        </ScrollView>

        <View
          style={[
            styles.bar,
            {
              gap: spacing.sm,
              backgroundColor: colors.surface,
              borderRadius: radius.lg,
              paddingHorizontal: spacing.md,
              paddingVertical: spacing.sm,
            },
          ]}
        >
          <TextInput
            accessibilityLabel={t('agent.input')}
            placeholder={t('agent.placeholder')}
            placeholderTextColor={colors.textSecondary}
            value={draft}
            onChangeText={setDraft}
            maxLength={MAX_QUESTION}
            multiline
            style={[typography.body, styles.input, { color: colors.text }]}
          />
          {chat.busy ? (
            <Pressable
              accessibilityLabel={t('agent.stop')}
              accessibilityRole="button"
              onPress={chat.stop}
            >
              <Ionicons name="stop-circle" size={32} color={colors.text} />
            </Pressable>
          ) : (
            <Pressable
              accessibilityLabel={t('agent.send')}
              accessibilityRole="button"
              accessibilityState={{ disabled: !draft.trim() }}
              disabled={!draft.trim()}
              onPress={() => void send()}
            >
              <Ionicons
                name="arrow-up-circle"
                size={32}
                color={draft.trim() ? colors.accent : colors.textSecondary}
              />
            </Pressable>
          )}
        </View>
        <Text style={[typography.caption, { color: colors.textSecondary, marginTop: spacing.xs }]}>
          {t('agent.notice')}
        </Text>
      </KeyboardAvoidingView>
    </Screen>
  );
}

function Question({ text }: { text: string }) {
  const { colors, spacing, radius, typography } = useTheme();
  return (
    <View
      style={[
        styles.question,
        { backgroundColor: colors.surface, borderRadius: radius.lg, padding: spacing.md },
      ]}
    >
      <Text selectable style={[typography.body, { color: colors.text }]}>
        {text}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  bar: { flexDirection: 'row', alignItems: 'center' },
  input: { flex: 1, maxHeight: 160, paddingVertical: 4 },
  question: { alignSelf: 'flex-end', maxWidth: '85%' },
});
