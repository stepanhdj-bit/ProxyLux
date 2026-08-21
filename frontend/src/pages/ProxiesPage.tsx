import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { useStore } from "../store";
import type { ProxyAccount } from "../types";

export default function ProxiesPage() {
  const { toast, refreshMe } = useStore();
  const [proxies, setProxies] = useState<ProxyAccount[]>([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(() => {
    setLoading(true);
    api
      .get<{ proxies: ProxyAccount[] }>("/api/v1/proxies")
      .then((d) => setProxies(d.proxies))
      .catch((e) => toast(e.message, true))
      .finally(() => setLoading(false));
  }, [toast]);

  useEffect(load, [load]);

  async function copy(px: ProxyAccount) {
    const line = px.connection_string ?? `${px.username}:${px.password}@${px.ip}:${px.port}`;
    try {
      await navigator.clipboard.writeText(line);
      toast("Скопировано");
    } catch {
      toast(line);
    }
  }

  async function renew(px: ProxyAccount, days: number) {
    try {
      await api.post(`/api/v1/proxies/${px.id}/renew`, { period_days: days });
      toast(`Продлено на ${days} дн.`);
      await refreshMe();
      load();
    } catch (e) {
      toast((e as Error).message, true);
    }
  }

  if (loading) return <>{[0, 1].map((i) => <div key={i} className="skeleton" />)}</>;
  if (!proxies.length)
    return (
      <div className="empty">
        <span className="ico">📦</span>
        У вас пока нет прокси
      </div>
    );

  return (
    <div>
      <h2>Мои прокси</h2>
      <p className="sub">{proxies.length} шт.</p>

      {proxies.map((px) => (
        <div className="card proxy-card" key={px.id}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <div>
              <div style={{ fontWeight: 700 }}>{px.country?.toUpperCase() ?? "—"} · {px.proxy_type.toUpperCase()}</div>
              <div className="sub">
                {px.protocol.toUpperCase()} · до {px.expire_at ? px.expire_at.slice(0, 10) : "—"}
              </div>
            </div>
            <span className="badge completed">{px.status}</span>
          </div>
          <div className="mono">{px.connection_string ?? `${px.ip}:${px.port}`}</div>
          <div className="row" style={{ gap: 8 }}>
            <button className="btn ghost copy-btn" onClick={() => copy(px)}>
              📋 Копировать
            </button>
            <button className="btn ghost" onClick={() => renew(px, 30)}>
              🔄 +30 дн.
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}
