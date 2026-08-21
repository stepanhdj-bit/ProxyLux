import { useState } from "react";
import { StoreProvider, Toasts, useStore } from "./store";
import CatalogPage from "./pages/CatalogPage";
import CartPage from "./pages/CartPage";
import ProxiesPage from "./pages/ProxiesPage";
import OrdersPage from "./pages/OrdersPage";
import ProfilePage from "./pages/ProfilePage";
import AdminPage from "./pages/AdminPage";

type Tab = "catalog" | "cart" | "proxies" | "orders" | "profile" | "admin";

function Shell() {
  const { me, cart, loading } = useStore();
  const [tab, setTab] = useState<Tab>("catalog");

  const tabs: { id: Tab; ico: string; label: string }[] = [
    { id: "catalog", ico: "🛒", label: "Каталог" },
    { id: "cart", ico: "🛍", label: "Корзина" },
    { id: "proxies", ico: "📦", label: "Прокси" },
    { id: "orders", ico: "🧾", label: "Заказы" },
    { id: "profile", ico: "👤", label: "Профиль" },
  ];
  if (me?.is_admin) tabs.push({ id: "admin", ico: "🛠", label: "Админ" });

  return (
    <div className="app">
      <header className="header">
        <div className="brand">
          <span className="dot">⚡</span> ProxyLux
        </div>
        <div className="balance-pill">
          {me ? `${Number(me.balance).toLocaleString("ru-RU")} ₽` : "—"}
        </div>
      </header>

      <main className="content">
        {loading ? (
          <>
            <div className="skeleton" />
            <div className="skeleton" />
            <div className="skeleton" />
          </>
        ) : (
          <>
            {tab === "catalog" && <CatalogPage onGoCart={() => setTab("cart")} />}
            {tab === "cart" && <CartPage onDone={() => { setTab("proxies"); }} />}
            {tab === "proxies" && <ProxiesPage />}
            {tab === "orders" && <OrdersPage />}
            {tab === "profile" && <ProfilePage />}
            {tab === "admin" && me?.is_admin && <AdminPage />}
          </>
        )}
      </main>

      <nav className="nav">
        {tabs.map((t) => (
          <button
            key={t.id}
            className={tab === t.id ? "active" : ""}
            onClick={() => setTab(t.id)}
          >
            <span className="ico">{t.ico}</span>
            {t.label}
            {t.id === "cart" && cart.length > 0 && (
              <span style={{ color: "var(--accent)", fontWeight: 800 }}>·{cart.length}</span>
            )}
          </button>
        ))}
      </nav>
      <Toasts />
    </div>
  );
}

export default function App() {
  return (
    <StoreProvider>
      <Shell />
    </StoreProvider>
  );
}
