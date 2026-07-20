/**
 * 本地关注列表 helper（localStorage 兜底）
 *
 * 说明：后端 /api/profile/watchlist 需登录鉴权，当前未在个股观察库强制登录，
 * 故用 localStorage 实现本地关注。明确标注"本地关注，仅保存在当前浏览器"，
 * 不伪装为云端同步。
 *
 * key: qs_watchlist_symbols
 */

const STORAGE_KEY = "qs_watchlist_symbols";

export interface LocalWatchItem {
  symbol: string;
  name: string;
  addedAt: string;
}

function read(): LocalWatchItem[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const arr = JSON.parse(raw);
    return Array.isArray(arr) ? arr : [];
  } catch {
    return [];
  }
}

function write(items: LocalWatchItem[]): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(items));
    // 触发同窗口其它组件更新
    window.dispatchEvent(new CustomEvent("qs-watchlist-changed"));
  } catch {
    // 忽略 quota / 隐私模式错误
  }
}

export function getLocalWatchlist(): LocalWatchItem[] {
  return read();
}

export function isWatched(symbol: string): boolean {
  return read().some((it) => it.symbol === symbol);
}

export function addLocalWatch(symbol: string, name: string): void {
  const items = read();
  if (items.some((it) => it.symbol === symbol)) return;
  items.push({ symbol, name, addedAt: new Date().toISOString() });
  write(items);
}

export function removeLocalWatch(symbol: string): void {
  const items = read().filter((it) => it.symbol !== symbol);
  write(items);
}

export function toggleLocalWatch(symbol: string, name: string): boolean {
  if (isWatched(symbol)) {
    removeLocalWatch(symbol);
    return false;
  }
  addLocalWatch(symbol, name);
  return true;
}

/** 订阅关注变化（跨组件同步） */
export function subscribeWatchlist(cb: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const handler = () => cb();
  window.addEventListener("qs-watchlist-changed", handler);
  window.addEventListener("storage", handler);
  return () => {
    window.removeEventListener("qs-watchlist-changed", handler);
    window.removeEventListener("storage", handler);
  };
}
