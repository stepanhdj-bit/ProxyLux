import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api } from "./api";
import type { CartItem, Me } from "./types";

interface Toast {
  id: number;
  text: string;
  error?: boolean;
}

interface Store {
  me: Me | null;
  loading: boolean;
  cart: CartItem[];
  toasts: Toast[];
  refreshMe: () => Promise<void>;
  refreshCart: () => Promise<void>;
  addToCart: (item: CartItem) => void;
  updateCartItem: (index: number, count: number) => void;
  removeCartItem: (index: number) => void;
  clearCart: () => void;
  toast: (text: string, error?: boolean) => void;
}

const Ctx = createContext<Store>(null as unknown as Store);

export function useStore() {
  return useContext(Ctx);
}

let toastId = 1;

export function StoreProvider({ children }: { children: React.ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [cart, setCart] = useState<CartItem[]>([]);
  const [toasts, setToasts] = useState<Toast[]>([]);

  const toast = useCallback((text: string, error?: boolean) => {
    const id = toastId++;
    setToasts((t) => [...t, { id, text, error }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 3200);
  }, []);

  const refreshMe = useCallback(async () => {
    try {
      setMe(await api.get<Me>("/api/v1/me"));
    } catch {
      /* бот откроется после загрузки */
    }
  }, []);

  const refreshCart = useCallback(async () => {
    try {
      const data = await api.get<{ items: CartItem[] }>("/api/v1/cart");
      setCart(data.items ?? []);
    } catch {
      /* ignore */
    }
  }, []);

  useEffect(() => {
    (async () => {
      await Promise.all([refreshMe(), refreshCart()]);
      setLoading(false);
    })();
  }, [refreshMe, refreshCart]);

  const addToCart = useCallback(
    (item: CartItem) => {
      setCart((c) => {
        const i = c.findIndex(
          (x) =>
            x.product_key === item.product_key &&
            x.country_code === item.country_code &&
            x.period_days === item.period_days &&
            x.protocol === item.protocol &&
            (x.provider ?? null) === (item.provider ?? null)
        );
        if (i >= 0) {
          const next = [...c];
          next[i] = { ...next[i], count: next[i].count + item.count };
          void api.post("/api/v1/cart", { items: next }).catch(() => {});
          return next;
        }
        const next = [...c, item];
        void api.post("/api/v1/cart", { items: next }).catch(() => {});
        return next;
      });
      toast("Добавлено в корзину");
    },
    [toast]
  );

  const updateCartItem = useCallback((index: number, count: number) => {
    setCart((c) => {
      let next = c.map((x, i) => (i === index ? { ...x, count } : x));
      if (count <= 0) next = next.filter((_, i) => i !== index);
      void api.post("/api/v1/cart", { items: next }).catch(() => {});
      return next;
    });
  }, []);

  const removeCartItem = useCallback((index: number) => {
    setCart((c) => {
      const next = c.filter((_, i) => i !== index);
      void api.post("/api/v1/cart", { items: next }).catch(() => {});
      return next;
    });
  }, []);

  const clearCart = useCallback(() => {
    setCart([]);
    void api.post("/api/v1/cart", { items: [] }).catch(() => {});
  }, []);

  const value = useMemo(
    () => ({
      me, loading, cart, toasts,
      refreshMe, refreshCart, addToCart, updateCartItem, removeCartItem, clearCart, toast,
    }),
    [me, loading, cart, toasts, refreshMe, refreshCart, addToCart, updateCartItem, removeCartItem, clearCart, toast]
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function Toasts() {
  const { toasts } = useStore();
  return (
    <div className="toast-wrap">
      {toasts.map((t) => (
        <div key={t.id} className={`toast ${t.error ? "error" : ""}`}>
          {t.text}
        </div>
      ))}
    </div>
  );
}
