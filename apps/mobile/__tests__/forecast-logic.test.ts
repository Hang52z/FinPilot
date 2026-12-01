import { fanGeometry } from '@/features/forecast/fan';
import { forecastErrorKey, formatParameter, targetPrice } from '@/features/forecast/format';
import { ApiError } from '@/services/api';

const bands = [
  { day: 1, p5: '90', p25: '95', p50: '100', p75: '105', p95: '110' },
  { day: 2, p5: '80', p25: '90', p50: '100', p75: '110', p95: '120' },
];

describe('fanGeometry', () => {
  const fan = fanGeometry(100, bands, { width: 200, height: 100, padding: 0 });

  it('starts at today and spans the bands', () => {
    expect(fan.x(0)).toBe(0);
    expect(fan.x(2)).toBe(200);
    expect(fan.y(120)).toBe(0); // highest 95th percentile at the top
    expect(fan.y(80)).toBe(100); // lowest 5th percentile at the bottom
    expect(fan.median).toBe('M0.0,50.0 L100.0,50.0 L200.0,50.0');
  });

  it('closes each band as an area from its low edge back along its high edge', () => {
    expect(fan.outer).toBe('M0.0,50.0 L100.0,75.0 L200.0,100.0 L200.0,0.0 L100.0,25.0 L0.0,50.0 Z');
    expect(fan.inner.startsWith('M0.0,50.0 L100.0,62.5')).toBe(true);
  });

  it('maps positions to days', () => {
    expect(fan.dayAt(-10)).toBe(0);
    expect(fan.dayAt(90)).toBe(1);
    expect(fan.dayAt(500)).toBe(2);
  });

  it('draws nothing before it has a size', () => {
    expect(fanGeometry(100, bands, { width: 0, height: 100, padding: 0 }).outer).toBe('');
  });
});

it('parses target prices', () => {
  expect(targetPrice(' $180 ')).toBe('180');
  expect(targetPrice('152.5525')).toBe('152.5525');
  expect(targetPrice('152.55255')).toBeNull();
  expect(targetPrice('-5')).toBeNull();
  expect(targetPrice('0')).toBeNull();
  expect(targetPrice('abc')).toBeNull();
});

it('formats parameters of any scale', () => {
  expect(formatParameter(0.00002, 'en')).toBe('0.00002');
  expect(formatParameter(2597.232289, 'en')).toBe('2,597');
  expect(formatParameter(5.846988, 'en')).toBe('5.847');
});

it('names forecast-specific errors only', () => {
  expect(forecastErrorKey(new ApiError(422, 'insufficient_history'))).toBe(
    'forecast.insufficientHistory',
  );
  expect(forecastErrorKey(new ApiError(503, 'provider_unavailable'))).toBeNull();
});
