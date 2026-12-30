// 登入憑證的存取 (localStorage;登一次就好,除非登出或過期)。
export interface Session { token: string; user: string; role: string; is_admin: boolean }

const KEY = "bg_session";

export function getSession(): Session | null {
  try {
    const s = JSON.parse(localStorage.getItem(KEY) ?? "null") as Session | null;
    return s?.token ? s : null;
  } catch { return null; }
}

export function setSession(s: Session): void {
  localStorage.setItem(KEY, JSON.stringify(s));
  localStorage.removeItem("bg_user");   // 舊版前端登入的鍵
}

export function clearSession(): void { localStorage.removeItem(KEY); }
