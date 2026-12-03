import { apiPost } from './api';

export type SignIn = { username: string; token: string; expires_at: string };

export const signIn = (username: string, password: string) =>
  apiPost<SignIn>('/auth/login', { username, password });
