import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { useStore } from "../store";

type Sub = "dashboard" | "orders" | "pricing" | "promocodes";

interface DashboardData {
  revenue_today: string;
  revenue_week: string;
  revenue_month: string;
  orders_count: number;
  completed_orders: number;
  users_count: number;
  avg_check: string;
  profit: string;
  expenses: string;
  margin: string;
  provider_balance: string | null;
  funnel: Record<string, number>;
  top_products: { name: string; count: number; revenue: string }[];
  top_countries: { name: string; count: number }[];
}

interface OrderRow {
  id: string;
  user_id: string;
  status: string;
  total_amount: string;
  base_cost: string;
  failure_reason?: string | null;
  created_at?: string;
}

interface PricingData {
  global: { rule_type: string; value: string };
  rules: any[];
  overrides: any[];
  products: { id: string; key: string; name: string }[];
  countries: { id: string; code: string; name: string; available: number }[];
}

interface PromoRow {
  id: string;
  code: string;
  discount_type: string;
  value: string;
  max_uses: number | null;
  used_count: number;
  is_active: boolean;
}

function Stat({ label, value, accent }: { label: string; value: string; accent?: boolean }) {
  return (
    <div className="card" style={{ padding: 14, marginBottom: 10 }}>
      <div className="sub">{label}</div>
      <div style={{ fontSize: 20, fontWeight: 800, color: accent ? "var(--accent)" : undefined }}>
        {value}
      </div>
    </div>
  );
}

export default function AdminPage() {
  const { toast } = useStore();
  const [sub, setSub] = useState<Sub>("dashboard");

  return (
    <div>
      <h2>Админ-панель</h2>
      <div className="chips" style={{ marginBottom: 14 }}>
        {(["dashboard", "orders", "pricing", "promocodes"] as Sub[]).map((s) => (
          <button key={s} className={`chip ${sub === s ? "selected" : ""}`} onClick={() => setSub(s)}>
            {s === "dashboard" && "📊 Дашборд"}
            {s === "orders" && "🛒 Заказы"}
            {s === "pricing" && "💰 Цены"}
            {s === "promocodes" && "🎁 Промокоды"}
          </button>
        ))}
      </div>

      {sub === "dashboard" && <Dashboard toast={toast} />}
      {sub === "orders" && <OrdersAdmin toast={toast} />}
      {sub === "pricing" && <PricingAdmin toast={toast} />}
      {sub === "promocodes" && <PromosAdmin toast={toast} />}
    </div>
  );
}

function Dashboard({ toast }: { toast: (t: string, e?: boolean) => void }) {
  const [d, setD] = useState<DashboardData | null>(null);

  const load = useCallback(() => {
    api
      .get<DashboardData>("/api/v1/admin/dashboard")
      .then(setD)
      .catch((e) => toast(e.message, true));
  }, [toast]);

  useEffect(load, [load]);
  if (!d) return <>{[0, 1, 2].map((i) => <div key={i} className="skeleton" />)}</>;

  const funnelMax = Math.max(1, ...Object.values(d.funnel));
  const funnel = [
    ["user_started", "👋 Старт"],
    ["catalog_opened", "🛒 Каталог"],
    ["checkout_started", "💳 Checkout"],
    ["payment_success", "✅ Оплата"],
    ["proxy_delivered", "📦 Выдача"],
  ] as const;

  return (
    <div>
      <Stat label="Выручка сегодня" value={`${Number(d.revenue_today).toLocaleString("ru-RU")} ₽`} accent />
      <div className="row" style={{ gap: 10 }}>
        <div style={{ flex: 1 }}><Stat label="Неделя" value={`${Number(d.revenue_week).toLocaleString("ru-RU")} ₽`} /></div>
        <div style={{ flex: 1 }}><Stat label="Месяц" value={`${Number(d.revenue_month).toLocaleString("ru-RU")} ₽`} /></div>
      </div>
      <div className="row" style={{ gap: 10 }}>
        <div style={{ flex: 1 }}><Stat label="Заказов" value={String(d.orders_count)} /></div>
        <div style={{ flex: 1 }}><Stat label="Пользователей" value={String(d.users_count)} /></div>
      </div>
      <div className="row" style={{ gap: 10 }}>
        <div style={{ flex: 1 }}><Stat label="Средний чек" value={`${Number(d.avg_check).toLocaleString("ru-RU")} ₽`} /></div>
        <div style={{ flex: 1 }}><Stat label="Прибыль" value={`${Number(d.profit).toLocaleString("ru-RU")} ₽`} /></div>
      </div>
      <div className="row" style={{ gap: 10 }}>
        <div style={{ flex: 1 }}><Stat label="Расходы (ProxyMania)" value={`${Number(d.expenses).toLocaleString("ru-RU")} ₽`} /></div>
        <div style={{ flex: 1 }}><Stat label="Маржа" value={`${d.margin}%`} /></div>
      </div>
      <Stat label="Баланс поставщика" value={d.provider_balance ? `${Number(d.provider_balance).toLocaleString("ru-RU")} ₽` : "—"} />

      <div className="section-title">Конверсия</div>
      <div className="card">
        {funnel.map(([key, label]) => (
          <div key={key} style={{ marginBottom: 10 }}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <span>{label}</span>
              <span style={{ fontWeight: 700 }}>{d.funnel[key] ?? 0}</span>
            </div>
            <div style={{ height: 6, background: "var(--bg3)", borderRadius: 4, marginTop: 4 }}>
              <div
                style={{
                  height: 6, width: `${((d.funnel[key] ?? 0) / funnelMax) * 100}%`,
                  background: "linear-gradient(90deg,#6366f1,#a855f7)", borderRadius: 4,
                  transition: "width .3s ease",
                }}
              />
            </div>
          </div>
        ))}
      </div>

      <div className="section-title">Топ товаров</div>
      <div className="card">
        {d.top_products.length === 0 && <div className="sub">Нет данных</div>}
        {d.top_products.map((p) => (
          <div className="row" key={p.name} style={{ justifyContent: "space-between", padding: "6px 0" }}>
            <span>{p.name}</span>
            <span className="sub">{p.count} шт · {Number(p.revenue).toLocaleString("ru-RU")} ₽</span>
          </div>
        ))}
      </div>

      <div className="section-title">Топ стран</div>
      <div className="card">
        {d.top_countries.length === 0 && <div className="sub">Нет данных</div>}
        {d.top_countries.map((c) => (
          <div className="row" key={c.name} style={{ justifyContent: "space-between", padding: "6px 0" }}>
            <span>{c.name}</span>
            <span className="sub">{c.count} шт</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function OrdersAdmin({ toast }: { toast: (t: string, e?: boolean) => void }) {
  const [orders, setOrders] = useState<OrderRow[]>([]);
  const [failed, setFailed] = useState<any[]>([]);
  const [stuck, setStuck] = useState<any[]>([]);

  const load = useCallback(() => {
    api.get<{ orders: OrderRow[] }>("/api/v1/admin/orders").then((d) => setOrders(d.orders)).catch((e) => toast(e.message, true));
    api.get<{ failed_orders: any[]; stuck_provider_orders: any[] }>("/api/v1/admin/errors").then((d) => {
      setFailed(d.failed_orders);
      setStuck(d.stuck_provider_orders);
    }).catch(() => {});
  }, [toast]);

  useEffect(load, [load]);

  async function act(orderId: string, kind: "retry" | "refund") {
    try {
      await api.post(`/api/v1/admin/orders/${orderId}/${kind}`);
      toast(kind === "retry" ? "Заказ отправлен на повторную обработку" : "Возврат выполнен");
      load();
    } catch (e) {
      toast((e as Error).message, true);
    }
  }

  return (
    <div>
      <div className="section-title">Ошибки: {failed.length}</div>
      {failed.map((f) => (
        <div className="card" key={f.id} style={{ padding: 12 }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span style={{ fontWeight: 700 }}>#{f.id.slice(0, 8)}</span>
            <button className="btn ghost" style={{ width: "auto", padding: "8px 14px" }} onClick={() => act(f.id, "retry")}>
              🔄 Повторить
            </button>
          </div>
          <div className="sub">{f.failure_reason}</div>
        </div>
      ))}
      {stuck.length > 0 && (
        <>
          <div className="section-title">Зависшие закупки: {stuck.length}</div>
          {stuck.map((s) => (
            <div className="card" key={s.id} style={{ padding: 12 }}>
              <div className="sub">order_item {s.order_item_id.slice(0, 8)} · {s.provider}</div>
            </div>
          ))}
        </>
      )}

      <div className="section-title">Заказы</div>
      {orders.map((o) => (
        <div className="card" key={o.id} style={{ padding: 12 }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span style={{ fontWeight: 700 }}>#{o.id.slice(0, 8)} · <span className="badge">{o.status}</span></span>
            <span style={{ fontWeight: 800 }}>{Number(o.total_amount).toLocaleString("ru-RU")} ₽</span>
          </div>
          <div className="row" style={{ gap: 8, marginTop: 8 }}>
            {o.status === "failed" && (
              <button className="btn ghost" style={{ width: "auto", padding: "8px 14px" }} onClick={() => act(o.id, "retry")}>
                🔄 Повторить
              </button>
            )}
            {["paid", "processing", "purchasing", "completed", "failed"].includes(o.status) && (
              <button className="btn ghost" style={{ width: "auto", padding: "8px 14px" }} onClick={() => act(o.id, "refund")}>
                ↩️ Возврат
              </button>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

function PricingAdmin({ toast }: { toast: (t: string, e?: boolean) => void }) {
  const [p, setP] = useState<PricingData | null>(null);
  const [countryId, setCountryId] = useState("");
  const [countryValue, setCountryValue] = useState("");
  const [productId, setProductId] = useState("");
  const [productValue, setProductValue] = useState("");

  const load = useCallback(() => {
    api.get<PricingData>("/api/v1/admin/pricing").then(setP).catch((e) => toast(e.message, true));
  }, [toast]);
  useEffect(load, [load]);

  async function putRule(body: object) {
    try {
      await api.put("/api/v1/admin/pricing/rule", body);
      toast("Правило сохранено");
      load();
    } catch (e) {
      toast((e as Error).message, true);
    }
  }

  if (!p) return <>{[0, 1].map((i) => <div key={i} className="skeleton" />)}</>;

  return (
    <div>
      <div className="card">
        <div className="sub">Глобальная наценка (default)</div>
        <div className="row" style={{ justifyContent: "space-between", marginTop: 6 }}>
          <span style={{ fontSize: 20, fontWeight: 800 }}>+{p.global.value}%</span>
          <span className="badge">{p.global.rule_type}</span>
        </div>
      </div>

      <div className="section-title">Наценка по стране</div>
      <div className="card">
        <select value={countryId} onChange={(e) => setCountryId(e.target.value)}>
          <option value="">— страна —</option>
          {p.countries.map((c) => (
            <option key={c.id} value={c.id}>{c.name} ({c.code})</option>
          ))}
        </select>
        <div className="row" style={{ gap: 8, marginTop: 8 }}>
          <input placeholder="+%" type="number" value={countryValue} onChange={(e) => setCountryValue(e.target.value)} />
          <button
            className="btn" style={{ width: "auto" }}
            onClick={() => putRule({ scope: "country", country_id: countryId, rule_type: "percent_markup", value: Number(countryValue), priority: 10 })}
          >
            Сохранить
          </button>
        </div>
      </div>

      <div className="section-title">Наценка по товару</div>
      <div className="card">
        <select value={productId} onChange={(e) => setProductId(e.target.value)}>
          <option value="">— товар —</option>
          {p.products.map((pr) => (
            <option key={pr.id} value={pr.id}>{pr.name}</option>
          ))}
        </select>
        <div className="row" style={{ gap: 8, marginTop: 8 }}>
          <input placeholder="+%" type="number" value={productValue} onChange={(e) => setProductValue(e.target.value)} />
          <button
            className="btn" style={{ width: "auto" }}
            onClick={() => putRule({ scope: "product", product_id: productId, rule_type: "percent_markup", value: Number(productValue), priority: 5 })}
          >
            Сохранить
          </button>
        </div>
      </div>

      <div className="section-title">Действующие правила</div>
      {p.rules.map((r) => (
        <div className="card" key={r.id} style={{ padding: 12 }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span>
              {r.scope} {r.rule_type === "percent_markup" ? `+${r.value}%` : `+${r.value} ₽`}
              {r.country_id && " · страна"}
              {r.product_id && " · товар"}
            </span>
            <button className="chip danger" onClick={() => api.delete(`/api/v1/admin/pricing/rule/${r.id}`).then(load)}>
              удалить
            </button>
          </div>
        </div>
      ))}

      <div className="section-title">Индивидуальные цены (override)</div>
      {p.overrides.map((o) => (
        <div className="card" key={o.id} style={{ padding: 12 }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span>{o.customer_price} ₽</span>
            <button className="chip danger" onClick={() => api.delete(`/api/v1/admin/pricing/override/${o.id}`).then(load)}>
              удалить
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}

function PromosAdmin({ toast }: { toast: (t: string, e?: boolean) => void }) {
  const [promos, setPromos] = useState<PromoRow[]>([]);
  const [form, setForm] = useState({ code: "", value: "", max_uses: "" });

  const load = useCallback(() => {
    api.get<{ promocodes: PromoRow[] }>("/api/v1/admin/promocodes").then((d) => setPromos(d.promocodes)).catch((e) => toast(e.message, true));
  }, [toast]);
  useEffect(load, [load]);

  async function create() {
    try {
      await api.post("/api/v1/admin/promocodes", {
        code: form.code,
        discount_type: "percent",
        value: Number(form.value),
        max_uses: form.max_uses ? Number(form.max_uses) : null,
      });
      toast("Промокод создан");
      setForm({ code: "", value: "", max_uses: "" });
      load();
    } catch (e) {
      toast((e as Error).message, true);
    }
  }

  return (
    <div>
      <div className="card">
        <div className="sub">Создать промокод</div>
        <div className="row" style={{ gap: 8, marginTop: 8 }}>
          <input placeholder="КОД" value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} />
          <input placeholder="%" type="number" value={form.value} onChange={(e) => setForm({ ...form, value: e.target.value })} />
        </div>
        <div className="row" style={{ gap: 8, marginTop: 8 }}>
          <input placeholder="лимит (опц.)" type="number" value={form.max_uses} onChange={(e) => setForm({ ...form, max_uses: e.target.value })} />
          <button className="btn" style={{ width: "auto" }} onClick={create}>Создать</button>
        </div>
      </div>

      {promos.map((p) => (
        <div className="card" key={p.id} style={{ padding: 12 }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span style={{ fontWeight: 700 }}>{p.code} · {p.discount_type === "percent" ? `-${p.value}%` : `-${p.value}₽`}</span>
            <span className={`badge ${p.is_active ? "completed" : ""}`}>{p.is_active ? "активен" : "выкл"}</span>
          </div>
          <div className="sub">использован: {p.used_count}{p.max_uses ? ` / ${p.max_uses}` : ""}</div>
          <div className="row" style={{ gap: 8, marginTop: 8 }}>
            <button className="btn ghost" style={{ width: "auto", padding: "8px 14px" }}
              onClick={() => api.post(`/api/v1/admin/promocodes/${p.id}/active`, { active: !p.is_active }).then(load)}>
              {p.is_active ? "Выключить" : "Включить"}
            </button>
            <button className="chip danger" onClick={() => api.delete(`/api/v1/admin/promocodes/${p.id}`).then(load)}>
              удалить
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}
