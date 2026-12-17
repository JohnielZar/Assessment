import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ApiError, api, onUnauthorized } from "./api";
import type { Role, User } from "./types";

interface AuthState {
  user: User | null;
  loading: boolean;
  login: (identifier: string, password: string) => Promise<User>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
  can: (permission: string) => boolean;
  is: (...roles: Role[]) => boolean;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const qc = useQueryClient();

  const refresh = useCallback(async () => {
    try {
      setUser(await api.get<User>("/auth/me"));
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) setUser(null);
      else throw err;
    }
  }, []);

  useEffect(() => {
    refresh()
      .catch(() => setUser(null))
      .finally(() => setLoading(false));
  }, [refresh]);

  // Tracks whether someone is signed in, so a 401 only clears cached data when a session actually ended.
  // (Before sign-in, /auth/me answers 401 by design; clearing then would also discard public queries.)
  const signedIn = useRef(false);
  useEffect(() => {
    signedIn.current = user !== null;
  }, [user]);

  useEffect(() => {
    onUnauthorized(() => {
      const hadSession = signedIn.current;
      signedIn.current = false;
      setUser(null);
      if (hadSession) qc.clear();
    });
  }, [qc]);

  const login = useCallback(async (identifier: string, password: string) => {
    const res = await api.post<{ user: User }>("/auth/login", { identifier, password });
    qc.clear();
    setUser(res.user);
    return res.user;
  }, [qc]);

  const logout = useCallback(async () => {
    try {
      await api.post("/auth/logout");
    } finally {
      setUser(null);
      qc.clear();
    }
  }, [qc]);

  const value = useMemo<AuthState>(() => ({
    user,
    loading,
    login,
    logout,
    refresh,
    can: (permission) => !!user?.permissions?.includes(permission),
    is: (...roles) => !!user && roles.includes(user.role),
  }), [user, loading, login, logout, refresh]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}

export function homePath(user: User | null): string {
  if (!user) return "/login";
  if (user.role === "student") return "/student";
  if (user.role === "system_admin") return "/admin";
  if (user.role === "school_admin") return "/school";
  return "/dashboard";
}
