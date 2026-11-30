import { renderRouter, screen } from 'expo-router/testing-library';

import i18n from '@/i18n';
import { healthy, mockApi, nvda } from '@/test-utils/mockApi';

let mockWidth = 390;
jest.mock('react-native/Libraries/Utilities/useWindowDimensions', () => ({
  __esModule: true,
  default: () => ({ width: mockWidth, height: 900, scale: 1, fontScale: 1 }),
}));

function windowWidth(width: number) {
  mockWidth = width;
}

beforeEach(async () => {
  await i18n.changeLanguage('en');
  mockApi({
    'GET /health': healthy,
    'GET /watchlist': { items: [nvda], source: 'tiingo', fetched_at: null },
    'GET /market/stocks/NVDA': {
      ...nvda,
      exchange: 'NASDAQ',
      description: null,
      currency: 'USD',
      source: 'tiingo',
      fetched_at: null,
    },
    'GET /market/stocks/NVDA/history': {
      symbol: 'NVDA',
      range: '1Y',
      source: 'tiingo',
      as_of: '2026-11-25',
      fetched_at: null,
      bars: [],
    },
  });
});

it('shows page titles in the content column on wide windows', async () => {
  windowWidth(1440);
  await renderRouter('./app');

  expect(await screen.findByRole('header', { name: 'Home' })).toBeOnTheScreen();
});

it('uses a page header aligned with the content on wide windows', async () => {
  windowWidth(1440);
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });

  expect(await screen.findByRole('button', { name: 'Back' })).toBeOnTheScreen();
  expect(screen.getByRole('header', { name: 'NVDA' })).toBeOnTheScreen();
});

it('keeps the native header on phones', async () => {
  windowWidth(390);
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });

  expect(await screen.findByText('$149.30')).toBeOnTheScreen();
  expect(screen.queryByRole('button', { name: 'Back' })).not.toBeOnTheScreen();
});
