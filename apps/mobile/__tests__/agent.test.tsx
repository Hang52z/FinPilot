import { act, fireEvent } from '@testing-library/react-native';
import { renderRouter, screen } from 'expo-router/testing-library';

import i18n from '@/i18n';
import { healthy, mockApi } from '@/test-utils/mockApi';

const settle = () => act(() => jest.advanceTimersByTimeAsync(400));

beforeEach(async () => {
  await i18n.changeLanguage('en');
});

const question = {
  id: 1,
  role: 'user',
  content: 'What did NVDA close at?',
  status: 'complete',
  error: null,
  tools: [],
  unsupported: [],
  model: null,
  input_tokens: 0,
  output_tokens: 0,
  cost: '0.000000',
  created_at: '2026-11-26T01:00:00Z',
};

const quoteCall = {
  name: 'get_stock_quote',
  arguments: { symbol: 'NVDA' },
  error: null,
  card: {
    type: 'quote',
    symbol: 'NVDA',
    name: 'NVIDIA Corp',
    currency: 'USD',
    close: '149.3000',
    date: '2026-11-25',
    change_pct: '-3.91',
  },
  sources: [{ tool: 'quote', source: 'tiingo', symbol: 'NVDA', as_of: '2026-11-25' }],
};

const answer = {
  ...question,
  id: 2,
  role: 'assistant',
  content: 'NVDA closed at **$149.30** on 2026-11-25. Fair value is about $212.',
  tools: [
    quoteCall,
    { ...quoteCall, name: 'get_valuation', error: 'company_not_found', card: null, sources: [] },
  ],
  unsupported: ['212'],
  model: 'gemma4:12b',
  input_tokens: 900,
  output_tokens: 40,
};

const conversation = {
  id: 7,
  title: 'What did NVDA close at?',
  updated_at: '2026-11-26T01:00:05Z',
  messages: [question, answer],
};

const stream = [
  { event: 'start', data: { conversation_id: 7, question } },
  { event: 'tool', data: { name: 'get_stock_quote' } },
  { event: 'tool_result', data: quoteCall },
  { event: 'delta', data: { text: 'NVDA closed at ' } },
  { event: 'delta', data: { text: '**$149.30**' } },
  { event: 'done', data: answer },
];

const routes = {
  'GET /health': healthy,
  'GET /watchlist': { items: [], source: 'tiingo', fetched_at: null },
  'GET /agent/conversations/7': conversation,
};

async function ask(text: string) {
  await fireEvent.changeText(screen.getByLabelText('Message'), text);
  await fireEvent.press(screen.getByRole('button', { name: 'Send' }));
}

it('streams an answer with its data, sources and unchecked numbers', async () => {
  const sent: Record<string, unknown>[] = [];
  mockApi({
    ...routes,
    'POST /agent/chat': ({ body }) => {
      sent.push(body as Record<string, unknown>);
      return { events: stream };
    },
  });
  await renderRouter('./app', { initialUrl: '/ai' });

  await ask('What did NVDA close at?');
  await settle();

  expect(sent).toHaveLength(1);
  expect(sent[0]).toMatchObject({
    conversation_id: null,
    message: 'What did NVDA close at?',
    language: 'en',
  });
  expect(String(sent[0].request_id).length).toBeGreaterThanOrEqual(8);

  // The stored conversation replaces the streamed answer.
  expect(await screen.findByText('NVIDIA Corp')).toBeOnTheScreen(); // the quote card
  expect(screen.getAllByText('What did NVDA close at?')).toHaveLength(2); // title and question
  expect(screen.getAllByText('$149.30')).toHaveLength(2); // bold in the answer, and the card
  expect(screen.getByText('Valuation: Not found')).toBeOnTheScreen();
  expect(screen.getByText('Not returned by a tool: 212')).toBeOnTheScreen();
  expect(screen.getByText('NVDA · Quote · Tiingo · Nov 25, 2026')).toBeOnTheScreen();
  expect(screen.getByRole('button', { name: 'Retry' })).toBeOnTheScreen();
  expect(screen.getByLabelText('Message')).toHaveDisplayValue('');
});

it('keeps the question when the assistant is not available', async () => {
  mockApi({
    ...routes,
    'POST /agent/chat': () => ({ status: 503, body: { error: 'llm_not_configured' } }),
  });
  await renderRouter('./app', { initialUrl: '/ai' });

  await ask('Hello');
  await settle();

  expect(screen.getByText('The assistant is not set up on the server')).toBeOnTheScreen();
  expect(screen.getByLabelText('Message')).toHaveDisplayValue('Hello');
});

it('stops an answer and shows what the server kept', async () => {
  const stopped = {
    ...answer,
    content: 'NVDA closed at',
    status: 'stopped',
    tools: [],
    unsupported: [],
  };
  let finished = false;
  mockApi({
    ...routes,
    'GET /agent/conversations/7': () => ({
      body: { ...conversation, messages: finished ? [question, stopped] : [question] },
    }),
    'POST /agent/chat': () => ({ events: stream.slice(0, 4), hold: true }),
  });
  await renderRouter('./app', { initialUrl: '/ai' });

  await ask('What did NVDA close at?');
  await settle();
  expect(screen.getByText('NVDA closed at')).toBeOnTheScreen();

  finished = true;
  await fireEvent.press(screen.getByRole('button', { name: 'Stop' }));
  await settle();

  expect(await screen.findByText('Stopped')).toBeOnTheScreen();
  expect(screen.getByRole('button', { name: 'Send' })).toBeOnTheScreen();
});

it('retries the last answer', async () => {
  const calls = mockApi({
    ...routes,
    'POST /agent/conversations/7/retry': () => ({
      events: [{ event: 'start', data: { conversation_id: 7, question: null } }, stream[5]],
    }),
  });
  await renderRouter('./app', { initialUrl: '/ai?c=7' });

  await fireEvent.press(await screen.findByRole('button', { name: 'Retry' }));
  await settle();

  expect(calls).toContain('POST /agent/conversations/7/retry');
  expect(await screen.findByText('Not returned by a tool: 212')).toBeOnTheScreen();
});

it('lists, opens and deletes conversations', async () => {
  const calls = mockApi({
    ...routes,
    'GET /agent/conversations': {
      conversations: [
        { id: 7, title: 'What did NVDA close at?', updated_at: '2026-11-26T01:00:05Z' },
      ],
    },
    'DELETE /agent/conversations/7': () => ({ status: 204 }),
  });
  await renderRouter('./app', { initialUrl: '/ai' });

  await fireEvent.press(screen.getByRole('button', { name: 'Conversations' }));
  await fireEvent.press(await screen.findByRole('button', { name: 'Delete' }));
  expect(calls).not.toContain('DELETE /agent/conversations/7');
  await fireEvent.press(screen.getByRole('button', { name: 'Confirm delete' }));
  await settle();
  expect(calls).toContain('DELETE /agent/conversations/7');

  await fireEvent.press(screen.getByText('What did NVDA close at?'));
  await settle();
  expect(calls).toContain('GET /agent/conversations/7');
});

it('shows the month’s AI usage in settings', async () => {
  mockApi({
    ...routes,
    'GET /agent/usage': {
      model: 'gemma4:12b',
      month: { answers: 3, input_tokens: 2500, output_tokens: 300, cost: '0.000000' },
      total: { answers: 3, input_tokens: 2500, output_tokens: 300, cost: '0.000000' },
      monthly_token_budget: 100000,
      input_price: '0',
      output_price: '0',
    },
  });
  await renderRouter('./app', { initialUrl: '/settings' });

  expect(await screen.findByText('gemma4:12b')).toBeOnTheScreen();
  expect(screen.getByText('2,800 of 100,000')).toBeOnTheScreen();
  expect(screen.getByText('$0.00')).toBeOnTheScreen();
});
