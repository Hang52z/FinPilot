import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';

import { ApiError, newRequestId } from '@/services/api';
import {
  deleteConversation,
  getConversation,
  getConversations,
  getUsage,
  streamChat,
  streamRetry,
  type ChatEvent,
  type Language,
  type ToolCall,
} from '@/services/agent';

const AGENT = ['agent'] as const;

export function useConversations() {
  return useQuery({ queryKey: [...AGENT, 'conversations'], queryFn: getConversations });
}

export function useConversation(id: number | null) {
  return useQuery({
    queryKey: [...AGENT, 'conversation', id],
    queryFn: () => getConversation(id as number),
    enabled: id !== null,
  });
}

export function useUsage() {
  return useQuery({ queryKey: [...AGENT, 'usage'], queryFn: getUsage });
}

export function useDeleteConversation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: deleteConversation,
    onSuccess: () => client.invalidateQueries({ queryKey: AGENT }),
  });
}

/** The answer being written: shown until the stored conversation is reloaded. */
export type Live = {
  /** The question being answered; null when retrying. */
  question: string | null;
  /** Its stored id, once the server has it. */
  questionId: number | null;
  text: string;
  tools: ToolCall[];
  /** The tool being called right now. */
  tool: string | null;
};

/** `started`: the server received the question, so it is in the stored conversation. */
type Outcome = { ok: true } | { ok: false; code: string; started: boolean };

/**
 * Sends questions and retries, streaming the answer into `live`. Each question has its own
 * request id, so a resent request is never stored twice. `stop` closes the stream; the server
 * keeps what was written.
 */
export function useChat(conversationId: number | null, onStart: (id: number) => void) {
  const client = useQueryClient();
  const [live, setLive] = useState<Live | null>(null);
  const controller = useRef<AbortController | null>(null);

  async function run(
    question: string | null,
    call: (onEvent: (e: ChatEvent) => void, signal: AbortSignal) => Promise<void>,
  ): Promise<Outcome> {
    const abort = new AbortController();
    controller.current = abort;
    setLive({ question, questionId: null, text: '', tools: [], tool: null });
    let started = false as boolean; // set by the event callback
    let failure = null as string | null;
    const onEvent = (e: ChatEvent) => {
      switch (e.event) {
        case 'start':
          started = true;
          onStart(e.data.conversation_id);
          setLive((l) => l && { ...l, questionId: e.data.question?.id ?? null });
          break;
        case 'tool':
          setLive((l) => l && { ...l, tool: e.data.name });
          break;
        case 'tool_result':
          setLive((l) => l && { ...l, tool: null, tools: [...l.tools, e.data] });
          break;
        case 'delta':
          setLive((l) => l && { ...l, text: l.text + e.data.text });
          break;
        case 'error':
          failure = e.data.error;
          break;
      }
    };
    try {
      await call(onEvent, abort.signal);
    } catch (error) {
      const code = error instanceof ApiError ? error.code : 'unknown';
      if (code !== 'aborted') failure = code;
    } finally {
      controller.current = null;
    }
    // The stored conversation replaces the live answer, whatever happened.
    if (started) await client.invalidateQueries({ queryKey: AGENT });
    setLive(null);
    return failure === null ? { ok: true } : { ok: false, code: failure, started };
  }

  return {
    live,
    busy: live !== null,
    send: (message: string, language: Language) =>
      run(message, (onEvent, signal) =>
        streamChat(
          { conversation_id: conversationId, request_id: newRequestId(), message, language },
          onEvent,
          signal,
        ),
      ),
    retry: (language: Language) =>
      conversationId === null
        ? Promise.resolve<Outcome>({ ok: true })
        : run(null, (onEvent, signal) => streamRetry(conversationId, language, onEvent, signal)),
    stop: () => controller.current?.abort(),
  };
}
