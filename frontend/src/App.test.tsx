import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";

vi.mock("./api/session", () => ({
  refreshAccessToken: vi.fn().mockResolvedValue(null),
  setAccessToken: vi.fn(),
  setUnauthorizedHandler: vi.fn(),
  getAccessToken: vi.fn().mockReturnValue(null),
  notifyUnauthorized: vi.fn(),
}));

vi.mock("./api/auth", () => ({
  loginUser: vi.fn(),
  registerUser: vi.fn(),
  logoutUser: vi.fn(),
  fetchMe: vi.fn(),
  resendVerification: vi.fn(),
  verifyEmail: vi.fn(),
  verifyEmailOnce: vi.fn(),
  updateProfile: vi.fn(),
  changePassword: vi.fn(),
}));

vi.mock("./api/cart", () => ({
  fetchCart: vi.fn(),
  addCartItem: vi.fn(),
  updateCartItem: vi.fn(),
  removeCartItem: vi.fn(),
  clearCart: vi.fn(),
  applyPromo: vi.fn(),
}));

vi.mock("./api/favorites", () => ({
  fetchFavorites: vi.fn(),
  addFavorite: vi.fn(),
  removeFavorite: vi.fn(),
}));

import { fetchCart } from "./api/cart";
import type { CartResponse } from "./types/cart";

const EMPTY_CART: CartResponse = {
  items: [],
  total_items: 0,
  total_cost: "0.00",
  hidden_items_count: 0,
};

beforeEach(() => {
  vi.mocked(fetchCart).mockReset().mockResolvedValue(EMPTY_CART);
});

describe("App / router", () => {
  it("создаёт маршруты и рендерит /login через lazy + layout", async () => {
    window.history.pushState({}, "", "/login");

    const { default: App } = await import("./App");
    render(<App />);

    expect(
      await screen.findByRole("heading", { name: "Вход" })
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "ShopFlow" })).toHaveAttribute(
      "href",
      "/"
    );
    expect(
      screen.getByRole("navigation", { name: "Основная навигация" })
    ).toBeInTheDocument();
    expect(fetchCart).toHaveBeenCalled();
  });

  it("таблица маршрутов содержит storefront и admin-ветки", async () => {
    const { router } = await import("./app/router");

    expect(router.routes).toHaveLength(1);
    const root = router.routes[0];
    expect(root.children).toHaveLength(2);
    const [storefront, admin] = root.children ?? [];
    expect(storefront?.children?.some((route) => route.index)).toBe(true);
    expect(admin?.path).toBe("admin");
    expect(admin?.children?.map((route) => route.path)).toEqual([
      undefined,
      "orders",
      "categories",
      "profile",
      "products",
      "users",
    ]);
  });
});
