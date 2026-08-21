import { useEffect, useState } from "react";
import { api } from "../api";
import { useStore } from "../store";
import type { OrderSummary } from "../types";

const STATUS: Record<string, string> = {
  created: "создан",
  pending_payment: "ждёт оплаты",
  paid: "оплачен",
  processing: "обрабатывается",
  purchasing: "закупается",
  completed: "выполнен",
  failed: "ошибка",
  refund_pending: "возврат",
  refunded: "возвращён",
  cancelled: "отменён",
};

export default function OrdersPage() {
  const { toast } = useStore();
  const [orders, setOrders] = useState<OrderSummary[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api
      .get<{ orders: OrderSummary[] }>("/api/v1/orders")
      .then((d) => setOrders(d.orders))
      .catch((e) => toast(e.message, true))
      .finally(() => setLoading(false));
  }, [toast]);

  if (loading) return <>{[0, 1].map((i) => <div key={i} className="skeleton" />)}</>;
  if (!orders.length)
    return (
      <div className="empty">
        <span className="ico">🧾</span>
        Заказов пока нет
      </div>
    );

  return (
    <div>
      <h2>История заказов</h2>
      {orders.map((o) => (
        <div className="card" key={o.id}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <div>
              <div style={{ fontWeight: 700 }}>#{o.id.slice(0, 8)}</div>
              <div className="sub">{o.created_at ? o.created_at.slice(0, 10) : ""}</div>
            </div>
            <span className={`badge ${o.status}`}>{STATUS[o.status] ?? o.status}</span>
          </div>
          <div className="row" style={{ justifyContent: "space-between", marginTop: 10 }}>
            <span className="sub">{o.items_count} поз.</span>
            <span style={{ fontWeight: 800 }}>{Number(o.total_amount).toLocaleString("ru-RU")} ₽</span>
          </div>
        </div>
      ))}
    </div>
  );
}
