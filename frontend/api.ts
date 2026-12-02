import type { Order, Product } from "./ControlCenter";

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

export async function createOrder(details: OrderPayload): Promise<Order> {
  const response = await request<{
    order: Omit<Order, "total" | "paymentStatus"> & {
      total: string;
      payment_status: "simulated";
    };
  }>("/api/orders/", {
    method: "POST",
    body: JSON.stringify({ ...details, payment_mode: "demo" }),
  });
  return {
    ...response.order,
    total: Number(response.order.total),
    paymentStatus: response.order.payment_status,
  };
}
