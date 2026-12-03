import type { Order, Product, User } from "./ControlCenter";

type ApiOrder = Omit<Order, "total" | "paymentStatus" | "lineItems"> & {
  total: string;
  payment_status: "unpaid" | "pending" | "paid" | "simulated";
  line_items: Order["lineItems"];
};

type ApiUser = Omit<User, "memberSince"> & {
  member_since: string;
};

type AccountResponse = {
  user: ApiUser | null;
  orders: ApiOrder[];
  order_count: number;
};

type AuthenticatedAccountResponse = {
  user: ApiUser;
  orders: ApiOrder[];
  order_count: number;
};

type PayFastPayment = {
  url: string;
  fields: Record<string, string>;
};

export type AccountSession = {
  user: User | null;
  orders: Order[];
};

export type CartItem = Product & {
  quantity: number;
  size: string;
};

type CartResponse = {
  items: Array<{
    product_id: number;
    name: string;
    category: string;
    price: string;
    image_url: string;
    color: string;
    sizes: string[];
    inventory: number;
    badge: string | null;
    size: string;
    quantity: number;
  }>;
  count: number;
  total: string;
};

export type OrderPayload = {
  full_name: string;
  email: string;
  phone: string;
  address: string;
  city: string;
  postal_code: string;
};

function mapOrder(order: ApiOrder): Order {
  return {
    ...order,
    total: Number(order.total),
    paymentStatus: order.payment_status,
    lineItems: order.line_items,
  };
}

function mapUser(user: ApiUser): User {
  return {
    ...user,
    memberSince: user.member_since,
  };
}

function mapAccount(response: AccountResponse): AccountSession {
  return {
    user: response.user ? mapUser(response.user) : null,
    orders: response.orders.map(mapOrder),
  };
}

function csrfToken(): string {
  const token = document.cookie
    .split("; ")
    .find((cookie) => cookie.startsWith("csrftoken="))
    ?.slice("csrftoken=".length);
  if (!token) {
    throw new Error("Missing CSRF token. Refresh the page and try again.");
  }
  return decodeURIComponent(token);
}

function errorMessage(payload: unknown, status: number): string {
  if (typeof payload === "object" && payload !== null) {
    if ("error" in payload && typeof payload.error === "string") {
      return payload.error;
    }
    if ("errors" in payload && typeof payload.errors === "object" && payload.errors !== null) {
      const messages = Object.values(payload.errors).flatMap((value) => {
        if (typeof value === "string") return [value];
        return Array.isArray(value)
          ? value.filter((item): item is string => typeof item === "string")
          : [];
      });
      if (messages.length) return messages.join(" ");
    }
  }
  return `Request failed (${status}).`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const method = init?.method ?? "GET";
  const headers = new Headers(init?.headers);
  headers.set("Accept", "application/json");
  if (init?.body) {
    headers.set("Content-Type", "application/json");
  }
  if (method !== "GET" && method !== "HEAD") {
    headers.set("X-CSRFToken", csrfToken());
  }

  const response = await fetch(path, {
    ...init,
    method,
    headers,
    credentials: "same-origin",
  });
  let payload: T | unknown;
  try {
    payload = await response.json();
  } catch {
    throw new Error(`The server returned an invalid response (${response.status}).`);
  }
  if (!response.ok) {
    throw new Error(errorMessage(payload, response.status));
  }
  return payload as T;
}

export async function fetchProducts(): Promise<Product[]> {
  const response = await request<{
    products: Array<Omit<Product, "price" | "badge"> & { price: string; badge: string | null }>;
  }>("/api/products/");
  return response.products.map((product) => ({
    ...product,
    price: Number(product.price),
    badge: product.badge ?? undefined,
  }));
}

export async function fetchCart(): Promise<CartItem[]> {
  const response = await request<CartResponse>("/api/cart/");
  return response.items.map((item) => ({
    id: item.product_id,
    name: item.name,
    category: item.category,
    price: Number(item.price),
    image: item.image_url,
    color: item.color,
    sizes: item.sizes,
    inventory: item.inventory,
    badge: item.badge ?? undefined,
    quantity: item.quantity,
    size: item.size,
  }));
}

export function addCartItem(productId: number, size: string): Promise<CartResponse> {
  return request("/api/cart/add/", {
    method: "POST",
    body: JSON.stringify({ product_id: productId, size, quantity: 1 }),
  });
}

export function updateCartItem(
  productId: number,
  size: string,
  quantity: number,
): Promise<CartResponse> {
  return request("/api/cart/update/", {
    method: "POST",
    body: JSON.stringify({ product_id: productId, size, quantity }),
  });
}

export async function createOrder(
  details: OrderPayload,
): Promise<{ order: Order; payment: PayFastPayment }> {
  const response = await request<{ order: ApiOrder; payment: PayFastPayment }>("/api/orders/", {
    method: "POST",
    body: JSON.stringify(details),
  });
  return { order: mapOrder(response.order), payment: response.payment };
}

export async function fetchAccount(): Promise<AccountSession> {
  return mapAccount(await request<AccountResponse>("/api/account/"));
}

export async function registerAccount(details: {
  name: string;
  email: string;
  password: string;
}): Promise<AccountSession> {
  const response = await request<AuthenticatedAccountResponse>("/api/account/register/", {
    method: "POST",
    body: JSON.stringify(details),
  });
  return mapAccount(response);
}

export async function loginAccount(details: {
  email: string;
  password: string;
}): Promise<AccountSession> {
  const response = await request<AuthenticatedAccountResponse>("/api/account/login/", {
    method: "POST",
    body: JSON.stringify(details),
  });
  return mapAccount(response);
}

export async function updateAccountProfile(details: {
  name: string;
  email: string;
  phone: string;
  address: string;
}): Promise<AccountSession> {
  const response = await request<AuthenticatedAccountResponse>("/api/account/profile/", {
    method: "POST",
    body: JSON.stringify(details),
  });
  return mapAccount(response);
}

export async function logoutAccount(): Promise<void> {
  await request<{ ok: boolean }>("/api/account/logout/", {
    method: "POST",
    body: JSON.stringify({}),
  });
}
