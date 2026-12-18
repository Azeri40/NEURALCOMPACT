import { api } from './client';

export interface User {
  id: number;
  email: string;
  displayName: string;
  affiliation: string | null;
  createdAt: string;
}

export interface Session {
  token: string;
  expiresIn: number;
  user: User;
}

export interface RegisterInput {
  displayName: string;
  email: string;
  password: string;
  affiliation?: string;
}

export interface LeaderboardEntry {
  rank: number;
  userId: number;
  displayName: string;
  points: number;
  efficiency: number;
  achievedAt: string;
}

export interface Submission {
  personalBest: boolean;
  bestPoints: number;
  rank: number;
}

export const authApi = {
  register: (input: RegisterInput) => api<Session>('/api/auth/register', { method: 'POST', json: input }),
  login: (email: string, password: string) => api<Session>('/api/auth/login', { method: 'POST', json: { email, password } }),
  me: () => api<User>('/api/auth/me'),
  stats: () => api<{ total: number }>('/api/users/stats'),
};

export const scoresApi = {
  leaderboard: (game: string, limit = 10) => api<LeaderboardEntry[]>(`/api/scores/${game}/leaderboard?limit=${limit}`),
  submit: (game: string, points: number, efficiency: number) =>
    api<Submission>('/api/scores', { method: 'POST', json: { game, points, efficiency } }),
};
