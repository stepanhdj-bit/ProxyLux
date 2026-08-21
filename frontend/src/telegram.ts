// Тонкая обёртка над Telegram WebApp SDK (без внешних зависимостей).

export interface TelegramWebApp {
  initData: string;
  initDataUnsafe?: { user?: { id: number; first_name?: string; username?: string } };
  colorScheme?: "light" | "dark";
  themeParams?: Record<string, string>;
  ready: () => void;
  expand: () => void;
  close: () => void;
  openTelegramLink?: (url: string) => void;
  hapticFeedback?: { impactOccurred: (s: string) => void };
}

export function tg(): TelegramWebApp | undefined {
  return (window as unknown as { Telegram?: { WebApp?: TelegramWebApp } }).Telegram?.WebApp;
}

export function initData(): string {
  return tg()?.initData ?? "";
}

export function applyTheme() {
  const app = tg();
  const p = app?.themeParams ?? {};
  const root = document.documentElement;
  const dark = app?.colorScheme !== "light";
  root.style.setProperty("--bg", p.bg_color ?? (dark ? "#0b0e14" : "#f5f6f8"));
  root.style.setProperty("--bg2", p.secondary_bg_color ?? (dark ? "#151a23" : "#ffffff"));
  root.style.setProperty("--text", p.text_color ?? (dark ? "#e8ecf3" : "#16181d"));
  root.style.setProperty("--hint", p.hint_color ?? (dark ? "#8b93a1" : "#6b7280"));
  root.style.setProperty("--accent", p.button_color ?? (dark ? "#6366f1" : "#4f46e5"));
  root.style.setProperty("--accent-text", p.button_text_color ?? "#ffffff");
  root.style.setProperty("--link", p.link_color ?? (dark ? "#818cf8" : "#4f46e5"));
  root.style.setProperty("--danger", p.destructive_text_color ?? "#ef4444");
  root.dataset.theme = dark ? "dark" : "light";
}
