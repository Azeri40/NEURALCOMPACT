import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { ApiError, tokenStore } from './api/client';
import { authApi, type RegisterInput, type Session, type User } from './api/endpoints';

interface Auth {
  user: User | null;
  /** True until a stored session has been checked against the backend. */
  restoring: boolean;
  register: (input: RegisterInput) => Promise<User>;
  login: (email: string, password: string) => Promise<User>;
  logout: () => void;
}

const Ctx = createContext<Auth | null>(null);
const USER_KEY = 'compactai.user';

function readCachedUser(): User | null {
  try {
    return JSON.parse(localStorage.getItem(USER_KEY) ?? 'null');
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(() => (tokenStore.get() ? readCachedUser() : null));
  const [restoring, setRestoring] = useState(() => !!tokenStore.get());

  const adopt = useCallback((session: Session) => {
    tokenStore.set(session.token);
    localStorage.setItem(USER_KEY, JSON.stringify(session.user));
    setUser(session.user);
    return session.user;
  }, []);

  const logout = useCallback(() => {
    tokenStore.clear();
    localStorage.removeItem(USER_KEY);
    setUser(null);
  }, []);

  // Re-validate a stored token once. An offline backend keeps the cached user;
  // only an explicit 401/404 ends the session.
  useEffect(() => {
    if (!tokenStore.get()) return;
    authApi
      .me()
      .then((u) => {
        localStorage.setItem(USER_KEY, JSON.stringify(u));
        setUser(u);
      })
      .catch((e) => {
        if (e instanceof ApiError && (e.status === 401 || e.status === 404)) logout();
      })
      .finally(() => setRestoring(false));
  }, [logout]);

  const value = useMemo<Auth>(
    () => ({
      user,
      restoring,
      register: async (input) => adopt(await authApi.register(input)),
      login: async (email, password) => adopt(await authApi.login(email, password)),
      logout,
    }),
    [user, restoring, adopt, logout],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth() {
  const v = useContext(Ctx);
  if (!v) throw new Error('useAuth must be used inside AuthProvider');
  return v;
}
