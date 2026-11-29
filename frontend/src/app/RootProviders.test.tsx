import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import { RootProviders } from "./RootProviders";
import { useAuth } from "../hooks/useAuth";
import { useCart } from "../hooks/useCart";
import { useFavorites } from "../hooks/useFavorites";
import { useToast } from "../hooks/useToast";
import type { CartResponse } from "../types/cart";

vi.mock("../api/session", () => ({
  refreshAccessToken: vi.fn().mockResolvedValue(null),
  setAccessToken: vi.fn(),
  setUnauthorizedHandler: vi.fn(),
  getAccessToken: vi.fn().mockReturnValue(null),
  notifyUnauthorized: vi.fn(),
}));

vi.mock("../api/auth", () => ({
  loginUser: vi.fn(),
  registerUser: vi.fn(),
  logoutUser: vi.fn(),
  fetchMe: vi.fn(),
}));

vi.mock("../api/cart", () => ({
  fetchCart: vi.fn(),
  addCartItem: vi.fn(),
  updateCartItem: vi.fn(),
  removeCartItem: vi.fn(),
  clearCart: vi.fn(),
  applyPromo: vi.fn(),
}));

vi.mock("../api/favorites", () => ({
  fetchFavorites: vi.fn(),
  addFavorite: vi.fn(),
  removeFavorite: vi.fn(),
}));

import { fetchCart } from "../api/cart";
import { fetchFavorites } from "../api/favorites";

const EMPTY_CART: CartResponse = {
  items: [],
  total_items: 0,
  total_cost: "0.00",
  hidden_items_count: 0,
};

function Probe() {
  const { loading } = useAuth();
  const { cart } = useCart();
  const { favorites } = useFavorites();
  const { showToast } = useToast();

  return (
    <div data-testid="probe">
      {loading ? "loading" : "ready"}|{cart?.total_items ?? "none"}|
      {favorites.length}|{typeof showToast}
    </div>
  );
}

beforeEach(() => {
  vi.mocked(fetchCart).mockReset().mockResolvedValue(EMPTY_CART);
  vi.mocked(fetchFavorites).mockReset().mockResolvedValue([]);
});

describe("RootProviders", () => {
  it("монтирует реальные провайдеры и рендерит Outlet", async () => {
    render(
      <MemoryRouter initialEntries={["/probe"]}>
        <Routes>
          <Route element={<RootProviders />}>
            <Route path="/probe" element={<Probe />} />
          </Route>
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByTestId("probe")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByTestId("probe")).toHaveTextContent("ready|0|0|function")
    );
    expect(fetchCart).toHaveBeenCalledTimes(1);
    expect(fetchFavorites).not.toHaveBeenCalled();
  });
});
