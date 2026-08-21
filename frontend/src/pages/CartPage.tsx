import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { useStore } from "../store";
import type { PricingPreview } from "../types";

export default function CartPage({ onDone }: { onDone: () => void }) {
  const { cart, updateCartItem, removeCartItem, clearCart, refreshMe, toast } = useStore();
  const [promo, setPromo] = useState("");
  const [preview, setPreview] = useState<PricingPreview | null>(null);
  const [paying, setPaying] = useState<"card" | "balance" | null>(null);

  useEffect(() => {
    if (!cart.length) {
      setPreview(null);
      return;
    }
    let cancelled = false;
    api
      .post<PricingPreview>("/api/v1/pricing/preview", { items: cart, promo_code: promo || undefined, method: "card" })
      .then((p) => !cancelled && setPreview(p))
      .catch(() => !cancelled && setPreview(null));
    return () => {
      cancelled = true;
    };
  }, [cart, promo]);

  const total = useMemo(() => preview?.total ?? "—", [preview]);

  async function pay(method: "card" | "balance") {
    setPaying(method);
    try {
      const res = await api.post<{ order_id: string; status: string; payment?: { confirmation_url?: string } | null }>(
        "/api/v1/orders",
        { items: cart, promo_code: promo || undefined, method }
      );
      clearCart();
      if (method === "card" && res.payment?.confirmation_url) {
        window.location.href = res.payment.confirmation_url;
      } else {
        toast("Заказ оплачен, получаем прокси…");
        await refreshMe();
        onDone();
      }
    } catch (e) {
      toast((e as Error).message, true);
    } finally {
      setPaying(null);
    }
  }

  if (!cart.length) {
    return (
      <div className="empty">
        <span className="ico">🛍</span>
        Корзина пуста
      </div>
    );
  }

  return (
    <div>
      <h2>Корзина</h2>
      <p className="sub">Проверьте заказ и выберите способ оплаты</p>

      {cart.map((item, i) => (
        <div className="card" key={i}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <div>
              <div style={{ fontWeight: 700 }}>
                {item.country_code.toUpperCase()} · {item.product_key.toUpperCase()}
              </div>
              <div className="sub">
                {item.period_days} дн. · {item.protocol.toUpperCase()}
              </div>
            </div>
            <button className="chip danger" onClick={() => removeCartItem(i)}>
              удалить
            </button>
          </div>
          <div className="row" style={{ justifyContent: "space-between", marginTop: 12 }}>
            <div className="stepper">
              <button onClick={() => updateCartItem(i, item.count - 1)}>−</button>
              <span className="val">{item.count}</span>
              <button onClick={() => updateCartItem(i, item.count + 1)}>+</button>
            </div>
            <div style={{ fontWeight: 800 }}>{preview?.items[i]?.total ?? "—"} ₽</div>
          </div>
        </div>
      ))}

      <div className="card">
        <div className="row" style={{ gap: 8 }}>
          <input placeholder="Промокод" value={promo} onChange={(e) => setPromo(e.target.value)} />
        </div>
        <div className="row" style={{ justifyContent: "space-between", marginTop: 14 }}>
          <span className="sub">Скидка</span>
          <span>{preview?.discount ?? "0"} ₽</span>
        </div>
        <div className="row" style={{ justifyContent: "space-between", marginTop: 6 }}>
          <span style={{ fontWeight: 700 }}>Итого</span>
          <span className="price-total">{total} ₽</span>
        </div>
      </div>

      <button className="btn" disabled={!!paying} onClick={() => pay("card")}>
        {paying === "card" ? <span className="spin" /> : "💳 Оплатить картой"}
      </button>
      <div style={{ height: 8 }} />
      <button className="btn secondary" disabled={!!paying} onClick={() => pay("balance")}>
        {paying === "balance" ? <span className="spin" /> : "💰 Оплатить с баланса"}
      </button>
    </div>
  );
}
