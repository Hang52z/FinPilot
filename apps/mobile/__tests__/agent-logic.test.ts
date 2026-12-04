import { answerSources, chatErrorKey, sourceToolKey, toolKey } from '@/features/agent/format';
import { parseInline, parseMarkdown } from '@/features/agent/markdown';
import type { ToolCall } from '@/services/agent';
import { parseEvents } from '@/services/api';

const plain = (text: string) => ({ text, bold: false, code: false });

describe('markdown', () => {
  it('reads bold and code inside text', () => {
    expect(parseInline('Close **$149.30** on `2026-11-25`.')).toEqual([
      plain('Close '),
      { text: '$149.30', bold: true, code: false },
      plain(' on '),
      { text: '2026-11-25', bold: false, code: true },
      plain('.'),
    ]);
  });

  it('reads headings, paragraphs, lists and tables', () => {
    const blocks = parseMarkdown(
      [
        '### Valuation',
        'NVDA trades above',
        'its DCF value.',
        '',
        '- Price: $149.30',
        '* DCF: $121.40',
        '1. First',
        '2. Second',
        '---',
        '| Metric | Value |',
        '| :--- | ---: |',
        '| Price | $149.30 |',
        '| Prob. | 18.7% |',
        'After the table',
      ].join('\n'),
    );

    expect(blocks.map((b) => b.type)).toEqual([
      'heading',
      'paragraph',
      'list',
      'list',
      'table',
      'paragraph',
    ]);
    expect(blocks[1]).toEqual({
      type: 'paragraph',
      text: [plain('NVDA trades above its DCF value.')],
    });
    expect(blocks[2]).toMatchObject({
      ordered: false,
      items: [[plain('Price: $149.30')], [plain('DCF: $121.40')]],
    });
    expect(blocks[3]).toMatchObject({ ordered: true });
    expect(blocks[4]).toEqual({
      type: 'table',
      header: [[plain('Metric')], [plain('Value')]],
      rows: [
        [[plain('Price')], [plain('$149.30')]],
        [[plain('Prob.')], [plain('18.7%')]],
      ],
    });
  });

  it('keeps code blocks and unknown syntax as text', () => {
    expect(parseMarkdown('```\na | b\n```\n> quoted')).toEqual([
      { type: 'paragraph', text: [{ text: 'a | b', bold: false, code: true }] },
      { type: 'paragraph', text: [plain('> quoted')] },
    ]);
  });
});

it('reads server-sent events as they arrive, keeping an incomplete one', () => {
  const first = parseEvents(
    'event: start\ndata: {"conversation_id":1}\n\nevent: delta\ndata: {"te',
  );
  expect(first.events).toEqual([{ event: 'start', data: { conversation_id: 1 } }]);
  const second = parseEvents(`${first.rest}xt":"Hi"}\r\n\r\n`);
  expect(second).toEqual({ events: [{ event: 'delta', data: { text: 'Hi' } }], rest: '' });
});

it('names tools, sources and errors', () => {
  expect(toolKey('get_price_forecast')).toBe('agent.tools.forecast');
  expect(toolKey('place_order')).toBe('agent.tools.other');
  expect(sourceToolKey('forecast')).toBe('agent.tools.forecast');
  expect(sourceToolKey('anything')).toBe('agent.tools.other');
  expect(chatErrorKey('llm_unavailable')).toBe('agent.errors.unavailable');
  expect(chatErrorKey('something_new')).toBe('errors.generic');

  const quote = { tool: 'quote', source: 'tiingo', symbol: 'NVDA', as_of: '2026-11-25' };
  const tool = (sources: ToolCall['sources']): ToolCall => ({
    name: 'x',
    arguments: {},
    error: null,
    card: null,
    sources,
  });
  const portfolio = { tool: 'portfolio', source: 'portfolio', symbol: null, as_of: null };
  expect(answerSources([tool([quote]), tool([quote, portfolio])])).toEqual([quote, portfolio]);
});
