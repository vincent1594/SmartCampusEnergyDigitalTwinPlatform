// 登入狀態。密碼由後端驗證 (webapi/auth.py),前端只保存後端發的憑證;
// 憑證過期或密碼更改 → 任一 API 回 401 時自動清除並回到登入畫面 (見 api/client.ts)。
import { createContext, useContext, useState, type ReactNode } from "react";
import { api } from "../api/client";
import { clearSession, getSession, setSession, type Session } from "./session";

interface AuthValue {
  user: string | null;
  role: string | null;
  isAdmin: boolean;   // 是否可見後台個資(訪客 IP / 回饋明細);後端另有把關
  authed: boolean;
  login: (user: string, pass: string) => Promise<void>;   // 失敗時丟出錯誤訊息
  logout: () => void;
}

const AuthCtx = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [s, setS] = useState<Session | null>(getSession);

  const login = async (user: string, password: string) => {
    const next = await api.login(user, password);
    setSession(next);
    setS(next);
  };

  const logout = () => { clearSession(); window.location.reload(); };

  return (
    <AuthCtx.Provider value={{ user: s?.user ?? null, role: s?.role ?? null, isAdmin: !!s?.is_admin, authed: !!s, login, logout }}>
      {children}
    </AuthCtx.Provider>
  );
}

export function useAuth(): AuthValue {
  const v = useContext(AuthCtx);
  if (!v) throw new Error("useAuth 必須在 AuthProvider 內使用");
  return v;
}
