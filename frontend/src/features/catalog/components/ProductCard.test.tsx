import { describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ProductCard } from "./ProductCard";
import { renderWithProviders } from "../../../test/render";
import type { AuthContextValue } from "../../../context/authContext";
import type { CartContextValue } from "../../../context/cartContext";
import type { FavoritesContextValue } from "../../../context/favoritesContext";
import type { ProductListItem } from "../../../types/product";
import type { CartResponse } from "../../../types/cart";
import type { UserResponse } from "../../../types/auth";

const USER: UserResponse = {
  public_id: "u-1",
  email: "ann@example.com",
  first_name: "Ann",
  last_name: "Lee",
  phone_number: "+7 999 000-00-00",
  role: "customer",
  status: "active",
  is_email_verified: true,
  created_at: "2026-01-01T00:00:00Z",
};

function makeProduct(
  overrides: Partial<ProductListItem> = {}
): ProductListItem {
  return {
    id: 1,
    name: "Куртка",
    cost: "1999.00",
    status: "available",
    cover_url: null,
    category: null,
    ...overrides,
  };
}

function cartWith(productId: number, quantity: number): CartResponse {
  return {
    items: [
      {
        product_id: productId,
        name: "Куртка",
        cover_url: null,
        quantity,
        snapshot_cost: "1999.00",
        current_cost: "1999.00",
        status: "available",
        is_available: true,
      },
    ],
    total_items: quantity,
    total_cost: "1999.00",
    hidden_items_count: 0,
  };
}

interface Options {
  product?: ProductListItem;
  auth?: Partial<AuthContextValue>;
  cart?: Partial<CartContextValue>;
  favorites?: Partial<FavoritesContextValue>;
  showToast?: ReturnType<typeof vi.fn>;
  onQuickView?: ReturnType<typeof vi.fn>;
}

function renderCard({
  product = makeProduct(),
  auth = {},
  cart = {},
  favorites = {},
  showToast = vi.fn(),
  onQuickView = vi.fn(),
}: Options = {}) {
  return renderWithProviders(
    <ProductCard product={product} index={0} onQuickView={onQuickView} />,
    { auth, cart, favorites, toast: { showToast } }
  );
}

describe("catalog ProductCard", () => {
  it("рендерит название, категорию-заглушку, цену и статус", () => {
    renderCard();

    expect(screen.getByText("Куртка")).toBeInTheDocument();
    expect(screen.getByText("Без категории")).toBeInTheDocument();
    expect(screen.getByText(/1\s*999/)).toBeInTheDocument();
    expect(screen.getByText("В наличии")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Подробнее" })).toHaveAttribute(
      "href",
      "/products/1"
    );
  });

  it("без обложки подставляет data-uri placeholder", () => {
    renderCard();

    const img = screen.getByRole("img", { name: "Куртка" });
    expect(img.getAttribute("src")).toMatch(/^data:image\/svg\+xml,/);
  });

  it("ошибка загрузки обложки → placeholder", () => {
    renderCard({ product: makeProduct({ cover_url: "https://x/y.jpg" }) });

    const img = screen.getByRole("img", { name: "Куртка" });
    expect(img).toHaveAttribute("src", "https://x/y.jpg");

    fireEvent.error(img);
    expect(img.getAttribute("src")).toMatch(/^data:image\/svg\+xml,/);
  });

  it("все три кнопки открывают quick view", async () => {
    const user = userEvent.setup();
    const onQuickView = vi.fn();
    renderCard({ onQuickView });

    await user.click(
      screen.getByRole("button", { name: "Быстрый просмотр: Куртка" })
    );
    await user.click(screen.getByRole("button", { name: "Куртка" }));
    await user.click(screen.getByRole("button", { name: "Быстрый просмотр" }));

    expect(onQuickView).toHaveBeenCalledTimes(3);
    expect(onQuickView).toHaveBeenCalledWith(makeProduct());
  });

  it("гость: избранное → toast info без toggle", async () => {
    const user = userEvent.setup();
    const showToast = vi.fn();
    const toggleFavorite = vi.fn();
    renderCard({ showToast, favorites: { toggleFavorite } });

    await user.click(screen.getByRole("button", { name: "В избранное" }));

    expect(showToast).toHaveBeenCalledWith(
      "Войдите, чтобы добавлять товары в избранное",
      "info"
    );
    expect(toggleFavorite).not.toHaveBeenCalled();
  });

  it("добавление в избранное: toggle + success toast", async () => {
    const user = userEvent.setup();
    const showToast = vi.fn();
    const toggleFavorite = vi.fn().mockResolvedValue(undefined);
    renderCard({
      auth: { user: USER },
      favorites: { toggleFavorite },
      showToast,
    });

    await user.click(screen.getByRole("button", { name: "В избранное" }));

    await waitFor(() => expect(toggleFavorite).toHaveBeenCalledWith(1));
    expect(showToast).toHaveBeenCalledWith("Добавлено в избранное", "success");
  });

  it("удаление из избранного: info toast", async () => {
    const user = userEvent.setup();
    const showToast = vi.fn();
    const toggleFavorite = vi.fn().mockResolvedValue(undefined);
    renderCard({
      auth: { user: USER },
      favorites: { isFavorite: () => true, toggleFavorite },
      showToast,
    });

    await user.click(
      screen.getByRole("button", { name: "Убрать из избранного" })
    );

    expect(showToast).toHaveBeenCalledWith("Удалено из избранного", "info");
  });

  it("ошибка избранного → error toast", async () => {
    const user = userEvent.setup();
    const showToast = vi.fn();
    const toggleFavorite = vi.fn().mockRejectedValue(new Error("fav boom"));
    renderCard({
      auth: { user: USER },
      favorites: { toggleFavorite },
      showToast,
    });

    await user.click(screen.getByRole("button", { name: "В избранное" }));

    await waitFor(() =>
      expect(showToast).toHaveBeenCalledWith("fav boom", "error")
    );
  });

  it("pending избранного → кнопка disabled", () => {
    renderCard({ favorites: { isPending: () => true } });

    expect(screen.getByRole("button", { name: "В избранное" })).toBeDisabled();
  });

  it("добавление в корзину: API + toast", async () => {
    const user = userEvent.setup();
    const addItem = vi.fn().mockResolvedValue(cartWith(1, 1));
    const showToast = vi.fn();
    renderCard({ cart: { addItem }, showToast });

    await user.click(screen.getByRole("button", { name: "В корзину" }));

    await waitFor(() => expect(addItem).toHaveBeenCalledWith(1, 1));
    expect(showToast).toHaveBeenCalledWith("«Куртка» добавлен в корзину");
  });

  it("pending добавления → 'Добавляем…' и disabled", async () => {
    const user = userEvent.setup();
    let resolveAdd: (value: CartResponse) => void = () => undefined;
    const addItem = vi.fn(
      () =>
        new Promise<CartResponse>((resolve) => {
          resolveAdd = resolve;
        })
    );
    renderCard({ cart: { addItem } });

    await user.click(screen.getByRole("button", { name: "В корзину" }));

    expect(
      screen.getByRole("button", { name: "Добавляем…" })
    ).toBeDisabled();

    resolveAdd(cartWith(1, 1));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "В корзину" })).toBeEnabled()
    );
  });

  it("ошибка добавления → error toast", async () => {
    const user = userEvent.setup();
    const addItem = vi.fn().mockRejectedValue(new Error("add boom"));
    const showToast = vi.fn();
    renderCard({ cart: { addItem }, showToast });

    await user.click(screen.getByRole("button", { name: "В корзину" }));

    await waitFor(() =>
      expect(showToast).toHaveBeenCalledWith("add boom", "error")
    );
  });

  it("недоступный товар → 'Недоступно' и disabled", () => {
    renderCard({ product: makeProduct({ status: "out_of_stock" }) });

    expect(
      screen.getByRole("button", { name: "Недоступно" })
    ).toBeDisabled();
    expect(screen.getByText("Нет в наличии")).toBeInTheDocument();
  });

  it("товар в корзине: степпер и updateItem", async () => {
    const user = userEvent.setup();
    const updateItem = vi.fn().mockResolvedValue(cartWith(1, 3));
    renderCard({ cart: { cart: cartWith(1, 2), updateItem } });

    expect(
      screen.getByRole("group", { name: "Количество в корзине" })
    ).toBeInTheDocument();
    expect(screen.getByText("2")).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: "Увеличить количество" })
    );

    await waitFor(() => expect(updateItem).toHaveBeenCalledWith(1, 3));
  });

  it("уменьшение с qty=1 не вызывает API", async () => {
    const user = userEvent.setup();
    const updateItem = vi.fn();
    renderCard({ cart: { cart: cartWith(1, 1), updateItem } });

    await user.click(
      screen.getByRole("button", { name: "Уменьшить количество" })
    );

    expect(updateItem).not.toHaveBeenCalled();
  });

  it("ошибка updateItem → error toast", async () => {
    const user = userEvent.setup();
    const showToast = vi.fn();
    const updateItem = vi.fn().mockRejectedValue(new Error("qty boom"));
    renderCard({
      cart: { cart: cartWith(1, 2), updateItem },
      showToast,
    });

    await user.click(
      screen.getByRole("button", { name: "Увеличить количество" })
    );

    await waitFor(() =>
      expect(showToast).toHaveBeenCalledWith("qty boom", "error")
    );
  });

  it("pending степпера → обе кнопки disabled", async () => {
    const user = userEvent.setup();
    let resolveUpdate: (value: CartResponse) => void = () => undefined;
    const updateItem = vi.fn(
      () =>
        new Promise<CartResponse>((resolve) => {
          resolveUpdate = resolve;
        })
    );
    renderCard({ cart: { cart: cartWith(1, 2), updateItem } });

    await user.click(
      screen.getByRole("button", { name: "Увеличить количество" })
    );

    expect(
      screen.getByRole("button", { name: "Увеличить количество" })
    ).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Уменьшить количество" })
    ).toBeDisabled();

    resolveUpdate(cartWith(1, 3));
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "Увеличить количество" })
      ).toBeEnabled()
    );
  });
});
