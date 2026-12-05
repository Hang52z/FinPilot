import { apiDelete, apiGet, apiPatch, apiPost } from './api';
import type { AlertKind } from './notifications';

export const ALERT_GROUPS = {
  price: ['price_above', 'price_below', 'change_pct'],
  risk: ['volatility', 'drawdown', 'downside', 'concentration'],
  earnings: ['earnings'],
} as const satisfies Record<string, readonly AlertKind[]>;
export type AlertGroup = keyof typeof ALERT_GROUPS;

export type Alert = {
  id: number;
  kind: AlertKind;
  /** Null for portfolio concentration. */
  symbol: string | null;
  /** A price for price_above/price_below, a percent otherwise; null for earnings. */
  threshold: string | null;
  cooldown_days: number;
  enabled: boolean;
  last_fired_on: string | null;
  created_at: string;
};

export type AlertBody = { kind: AlertKind; symbol?: string; threshold?: string };

export const getAlerts = () => apiGet<{ alerts: Alert[] }>('/alerts');
export const createAlert = (body: AlertBody) => apiPost<Alert>('/alerts', body);
export const setAlertEnabled = (id: number, enabled: boolean) =>
  apiPatch(`/alerts/${id}`, { enabled });
export const deleteAlert = (id: number) => apiDelete(`/alerts/${id}`);
