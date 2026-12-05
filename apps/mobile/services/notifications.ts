import { apiGet, apiPost, apiPut } from './api';

export type Category = 'report' | 'price' | 'risk' | 'earnings';

export type AlertKind =
  | 'price_above'
  | 'price_below'
  | 'change_pct'
  | 'volatility'
  | 'drawdown'
  | 'downside'
  | 'concentration'
  | 'earnings';

/** Data, not text: the app writes the words in the reader's language. */
export type Payload =
  | { type: 'report'; date: string; count: number }
  | {
      type: 'alert';
      alert: Exclude<AlertKind, 'earnings'>;
      alert_id: number;
      symbol: string | null;
      value: string | null;
      threshold: string | null;
      date: string;
    }
  | {
      type: 'earnings';
      alert: 'earnings';
      alert_id: number;
      symbol: string;
      date: string;
      form: string;
      filed: string;
      items: string[];
      filing_url: string;
      revenue_growth: string | null;
      earnings_growth: string | null;
    };

export type Notification = {
  id: number;
  category: Category;
  payload: Payload;
  /** App route the notification opens. */
  url: string;
  created_at: string;
  read: boolean;
};

export type Inbox = { notifications: Notification[]; unread: number };

export type NotificationSettings = {
  timezone: string;
  /** "HH:MM:SS" in `timezone` */
  daily_time: string;
  language: 'en' | 'zh';
  report: boolean;
  price: boolean;
  risk: boolean;
  earnings: boolean;
};

export const getInbox = () => apiGet<Inbox>('/notifications');
export const markRead = () => apiPost<null>('/notifications/read', {});
export const getNotificationSettings = () =>
  apiGet<NotificationSettings>('/notifications/settings');
export const saveNotificationSettings = (body: NotificationSettings) =>
  apiPut<NotificationSettings>('/notifications/settings', body);
