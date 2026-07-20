"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { clearAuthNotice, clearClientSession } from "@/lib/api";

interface User {
  username: string;
  phone?: string;
  user_id?: string;
  display_name: string;
  role: string;
}

interface AuthContextType {
  user: User | null;
  token: string | null;
  login: (identifier: string, password: string, redirectTo?: string | null) => Promise<void>;
  register: (phone: string, userId: string, password: string, redirectTo?: string | null) => Promise<void>;
  logout: () => void;
  loading: boolean;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

function mapValidationMessage(field: string, message: string): string {
  if (field === "phone") {
    if (/required/i.test(message)) return "手机号不能为空";
    return "手机号格式不正确，请输入 11 位手机号";
  }
  if (field === "user_id" || field === "userId") {
    if (/required/i.test(message)) return "用户ID不能为空";
    return "用户ID格式不正确，请检查后重试";
  }
  if (field === "password") {
    if (/required/i.test(message)) return "密码不能为空";
    return "密码格式不正确，请检查后重试";
  }
  if (field === "confirm_password") return "确认密码不能为空";
  return "";
}

export function normalizeApiError(body: unknown, fallback: string): string {
  if (!body) return fallback;
  if (typeof body === "string") return body || fallback;
  if (typeof body !== "object") return fallback;

  const payload = body as Record<string, unknown>;

  if (typeof payload.detail === "string" && payload.detail.trim()) return payload.detail;
  if (typeof payload.message === "string" && payload.message.trim()) return payload.message;

  if (Array.isArray(payload.detail)) {
    const messages = payload.detail
      .map((item) => {
        if (!item || typeof item !== "object") return "";
        const entry = item as Record<string, unknown>;
        const msg = typeof entry.msg === "string" ? entry.msg : "";
        const loc = Array.isArray(entry.loc) ? entry.loc : [];
        const field = typeof loc[loc.length - 1] === "string" ? String(loc[loc.length - 1]) : "";
        return mapValidationMessage(field, msg) || msg;
      })
      .filter(Boolean);

    if (messages.length > 0) return messages.join("；");
    return fallback;
  }

  if (payload.detail && typeof payload.detail === "object") {
    const detail = payload.detail as Record<string, unknown>;
    if (typeof detail.message === "string" && detail.message.trim()) return detail.message;
    if (typeof detail.msg === "string" && detail.msg.trim()) return detail.msg;
  }

  return fallback;
}

async function readJsonSafe(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    return null;
  }
}

function userFromPayload(data: { username: string; phone?: string; user_id?: string; display_name: string; role: string }) {
  return {
    username: data.username,
    phone: data.phone,
    user_id: data.user_id,
    display_name: data.display_name,
    role: data.role,
  };
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const handleLogout = () => {
      setToken(null);
      setUser(null);
    };
    window.addEventListener("auth:logout", handleLogout);
    return () => window.removeEventListener("auth:logout", handleLogout);
  }, []);

  useEffect(() => {
    // Remove legacy script-readable credentials. Authentication now uses a
    // same-origin HttpOnly cookie issued by the backend.
    window.localStorage.removeItem("token");
    window.localStorage.removeItem("user");
    window.sessionStorage.removeItem("token");
    window.sessionStorage.removeItem("user");

    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 8000);

    fetch("/api/auth/me", {
      credentials: "same-origin",
      signal: controller.signal,
    })
      .then(async (response) => {
        if (!response.ok) return setUser(null);
        setUser(userFromPayload(await response.json()));
      })
      .catch(() => undefined)
      .finally(() => {
        window.clearTimeout(timeout);
        setLoading(false);
      });
  }, []);

  const login = async (identifier: string, password: string, redirectTo?: string | null) => {
    let response: Response;
    try {
      response = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ identifier, password }),
      });
    } catch {
      throw new Error("无法连接服务器，请检查后端服务是否启动");
    }

    if (!response.ok) {
      const errorBody = await readJsonSafe(response);
      throw new Error(normalizeApiError(errorBody, "手机号、用户ID或密码错误，请检查后重试"));
    }

    const data = await response.json();
    clearAuthNotice();
    const userData = userFromPayload(data);
    setToken(null);
    setUser(userData);
    const target = redirectTo && redirectTo.startsWith("/") ? redirectTo : data.role === "admin" ? "/admin" : "/dashboard";
    window.location.href = target;
  };

  const register = async (phone: string, userId: string, password: string, redirectTo?: string | null) => {
    let response: Response;
    try {
      response = await fetch("/api/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ phone, user_id: userId, password }),
      });
    } catch {
      throw new Error("无法连接服务器，请检查后端服务是否启动");
    }

    if (!response.ok) {
      const errorBody = await readJsonSafe(response);
      throw new Error(normalizeApiError(errorBody, "注册失败，请检查填写信息后重试"));
    }

    const data = await response.json();
    clearAuthNotice();
    const userData = userFromPayload(data);
    setToken(null);
    setUser(userData);
    const target = redirectTo && redirectTo.startsWith("/") ? redirectTo : data.role === "admin" ? "/admin" : "/dashboard";
    window.location.href = target;
  };

  const logout = () => {
    setToken(null);
    setUser(null);
    if (typeof window !== "undefined") {
      void fetch("/api/auth/logout", { method: "POST", credentials: "same-origin" });
      clearClientSession("logged_out");
      window.location.replace("/login");
    }
  };

  return <AuthContext.Provider value={{ user, token, login, register, logout, loading }}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within AuthProvider");
  return context;
}
