export interface Me {
  id: string;
  telegram_id: number;
  username?: string;
  first_name?: string;
  balance: string;
  currency: string;
  language_code: string;
  referral_code: string;
  is_admin?: boolean;
}

export interface CatalogCountry {
  id: string;
  code: string;
  name: string;
  iso2?: string | null;
  is_shared: boolean;
  available: number;
  provider?: string;
}

export interface CatalogProduct {
  id: string;
  key: string;
  name: string;
  icon?: string | null;
  proxy_type: string;
  provider?: string;
  countries: CatalogCountry[];
}

export interface CartItem {
  product_key: string;
  country_code: string;
  type: string;
  period_days: number;
  count: number;
  protocol: string;
  provider?: string;
}

export interface OrderSummary {
  id: string;
  status: string;
  total_amount: string;
  currency: string;
  created_at?: string;
  items_count: number;
}

export interface ProxyAccount {
  id: string;
  ip?: string | null;
  port?: string | null;
  username?: string | null;
  password?: string | null;
  protocol: string;
  proxy_type: string;
  country?: string | null;
  expire_at?: string | null;
  status: string;
  auto_renew: boolean;
  connection_string?: string | null;
}

export interface PricingItem {
  product_key: string;
  country_code: string;
  count: number;
  period_days: number;
  protocol: string;
  unit_cost: string;
  unit_price: string;
  total: string;
}

export interface PricingPreview {
  items: PricingItem[];
  subtotal: string;
  discount: string;
  total: string;
  promo_ok: boolean;
}
