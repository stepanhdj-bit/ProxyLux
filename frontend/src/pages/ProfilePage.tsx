import { useEffect, useState } from "react";
import { api } from "../api";
import { useStore } from "../store";

export default function ProfilePage() {
  const { me, refreshMe, toast } = useStore();
  const [txs, setTxs] = useState<{ type: string; amount: string; created_at?: string }[]>([]);
  const [ref, setRef] = useState<{ invited: number; earned: string; referral_link: string } | null>(null);
  const [topup, setTopup] = useState("");

  useEffect(() => {
    api
      .get<{ transactions: { type: string; amount: string; created_at?: string }[] }>("/api/v1/balance/transactions")
      .then((d) => setTxs(d.transactions))
      .catch(() => {});
    api
      .get<{ invited: number; earned: string; referral_link: string }>("/api/v1/referrals")
      .then((d) => setRef(d))
      .catch(() => {});
  }, []);

  async function doTopup() {
    const amount = Number(topup);
    if (!amount || amount <= 0) return;
    try {
      const r = await api.post<{ confirmation_url: string }>("/api/v1/balance/topup", { amount });
      window.location.href = r.confirmation_url;
    } catch (e) {
      toast((e as Error).message, true);
    }
  }

  async function copyRef() {
    if (!ref) return;
    try {
      await navigator.clipboard.writeText(ref.referral_link);
      toast("Ссылка скопирована");
    } catch {
      toast(ref.referral_link);
    }
  }

  return (
    <div>
      <h2>Профиль</h2>
      <div className="card">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div>
            <div className="sub">Баланс</div>
            <div className="price-total">{me ? Number(me.balance).toLocaleString("ru-RU") : "—"} ₽</div>
          </div>
          <button className="btn" style={{ width: "auto", padding: "12px 18px" }} onClick={() => refreshMe()}>
            ↻
          </button>
        </div>
        <div className="row" style={{ gap: 8, marginTop: 12 }}>
          <input placeholder="Сумма пополнения" type="number" value={topup} onChange={(e) => setTopup(e.target.value)} />
          <button className="btn" style={{ width: "auto" }} onClick={doTopup}>
            Пополнить
          </button>
        </div>
      </div>

      <div className="card">
        <div className="section-title" style={{ margin: 0 }}>
          🎁 Реферальная программа
        </div>
        {ref ? (
          <>
            <div className="mono">{ref.referral_link}</div>
            <div className="row" style={{ justifyContent: "space-between", marginTop: 8 }}>
              <span className="sub">👥 Приглашено: {ref.invited}</span>
              <span className="sub">💰 Заработано: {Number(ref.earned).toLocaleString("ru-RU")} ₽</span>
            </div>
            <button className="btn ghost" style={{ marginTop: 10 }} onClick={copyRef}>
              Копировать ссылку
            </button>
          </>
        ) : (
          <div className="sub">Загрузка…</div>
        )}
      </div>

      <div className="section-title">Последние операции</div>
      {txs.length === 0 && <div className="sub">Пока нет операций</div>}
      {txs.map((tx, i) => (
        <div className="card" key={i} style={{ padding: "12px 16px" }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span>{tx.type}</span>
            <span style={{ fontWeight: 700, color: Number(tx.amount) > 0 ? "var(--ok)" : "var(--text)" }}>
              {Number(tx.amount) > 0 ? "+" : ""}
              {Number(tx.amount).toLocaleString("ru-RU")} ₽
            </span>
          </div>
        </div>
      ))}
    </div>
  );
}
