import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { useStore } from "../store";
import type { CatalogProduct, CartItem, PricingPreview } from "../types";

const PERIODS: Record<string, number[]> = {
  ipv4: [30, 60, 90, 180],
  ipv4_shared: [30, 60, 90, 180],
  ipv6: [3, 7, 14, 30, 60, 90, 180],
};
const COUNTS = [1, 5, 10, 25, 50, 100];

function flagOf(country?: string) {
  if (!country) return "🌐";
  const code = country.toUpperCase();
  const codePoints = Array.from(code, (c) => 0x1f1e6 + c.charCodeAt(0) - 65);
  return String.fromCodePoint(...codePoints);
}

export default function CatalogPage({ onGoCart }: { onGoCart: () => void }) {
  const { addToCart, toast } = useStore();
  const [products, setProducts] = useState<CatalogProduct[]>([]);
  const [loading, setLoading] = useState(true);
  const [product, setProduct] = useState<CatalogProduct | null>(null);
  const [country, setCountry] = useState<string | null>(null);
  const [period, setPeriod] = useState<number>(30);
  const [count, setCount] = useState<number>(1);
  const [protocol, setProtocol] = useState<string>("https");
  const [preview, setPreview] = useState<PricingPreview | null>(null);
  const [previewing, setPreviewing] = useState(false);

  useEffect(() => {
    api
      .get<{ products: CatalogProduct[] }>("/api/v1/catalog")
      .then((d) => {
        setProducts(d.products);
        if (d.products[0]) {
          setProduct(d.products[0]);
          setPeriod(PERIODS[d.products[0].key]?.[0] ?? 30);
        }
      })
      .catch((e) => toast(e.message, true))
      .finally(() => setLoading(false));
  }, []);

  const countries = useMemo(() => product?.countries ?? [], [product]);
  const selectedCountry = useMemo(() => countries.find((c) => c.code === country), [countries, country]);

  const item: CartItem | null = useMemo(
    () =>
      product && country
        ? {
            product_key: product.key,
            country_code: country,
            type: product.proxy_type,
            period_days: period,
            count,
            protocol,
            provider: product.provider,
          }
        : null,
    [product, country, period, count, protocol]
  );

  useEffect(() => {
    if (!item) return;
    let cancelled = false;
    setPreviewing(true);
    api
      .post<PricingPreview>("/api/v1/pricing/preview", { items: [item], method: "card" })
      .then((p) => !cancelled && setPreview(p))
      .catch(() => !cancelled && setPreview(null))
      .finally(() => !cancelled && setPreviewing(false));
    return () => {
      cancelled = true;
    };
  }, [item]);

  const outOfStock =
    selectedCountry && selectedCountry.available >= 0
      ? selectedCountry.available < count
      : false; // -1 = наличие неизвестно (IPv6) — проверяется при покупке

  if (loading) return <>{[0, 1, 2].map((i) => <div key={i} className="skeleton" />)}</>;

  return (
    <div>
      <h2>Каталог прокси</h2>
      <p className="sub">Выберите тип, страну и параметры</p>

      <div className="section-title">Тип</div>
      <div className="chips">
        {products.map((p) => (
          <button
            key={p.key}
            className={`chip ${product?.key === p.key ? "selected" : ""}`}
            onClick={() => {
              setProduct(p);
              setCountry(null);
              setPeriod(PERIODS[p.key]?.[0] ?? 30);
            }}
          >
            {p.icon} {p.name}
          </button>
        ))}
      </div>

      <div className="section-title">Страна</div>
      <div className="card" style={{ padding: "4px 14px" }}>
        {countries.map((c) => (
          <div key={c.code} className="country-row" onClick={() => setCountry(c.code)}>
            <div className="row">
              <span className="flag">{flagOf(c.iso2 || c.code.slice(0, 2))}</span>
              <div>
                <div style={{ fontWeight: 600 }}>{c.name}</div>
                <div className={`avail ${c.available !== 0 ? "ok" : ""}`}>
                  {c.available < 0
                    ? "в наличии"
                    : c.available > 0
                      ? `в наличии: ${c.available}`
                      : "нет в наличии"}
                </div>
              </div>
            </div>
            {country === c.code && <span style={{ color: "var(--accent)", fontWeight: 800 }}>✓</span>}
          </div>
        ))}
      </div>

      {country && (
        <>
          <div className="section-title">Срок</div>
          <div className="chips">
            {(PERIODS[product?.key ?? "ipv4"] ?? []).map((p) => (
              <button key={p} className={`chip ${period === p ? "selected" : ""}`} onClick={() => setPeriod(p)}>
                {p} дн.
              </button>
            ))}
          </div>

          <div className="section-title">Количество</div>
          <div className="chips">
            {COUNTS.map((c) => (
              <button key={c} className={`chip ${count === c ? "selected" : ""}`} onClick={() => setCount(c)}>
                {c}
              </button>
            ))}
          </div>
          <div style={{ marginTop: 8 }}>
            <input
              type="number"
              min={1}
              max={10000}
              value={count}
              onChange={(e) => setCount(Math.max(1, Number(e.target.value) || 1))}
            />
          </div>

          <div className="section-title">Протокол</div>
          <div className="chips">
            <button className={`chip ${protocol === "https" ? "selected" : ""}`} onClick={() => setProtocol("https")}>
              HTTPS
            </button>
            <button className={`chip ${protocol === "socks5" ? "selected" : ""}`} onClick={() => setProtocol("socks5")}>
              SOCKS5
            </button>
          </div>

          <div className="card" style={{ marginTop: 16 }}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <div>
                <div className="sub">Итого</div>
                <div className="price-total">
                  {previewing ? <span className="spin" /> : `${preview?.total ?? "—"} ₽`}
                </div>
                {preview && (
                  <div className="sub">
                    себестоимость {preview.items[0]?.unit_cost} ₽ / шт
                  </div>
                )}
              </div>
              <button
                className="btn"
                style={{ width: "auto", padding: "14px 26px" }}
                disabled={outOfStock || previewing || !item}
                onClick={() => {
                  if (!item) return;
                  addToCart(item);
                  onGoCart();
                }}
              >
                {outOfStock ? "Нет в наличии" : "В корзину"}
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
