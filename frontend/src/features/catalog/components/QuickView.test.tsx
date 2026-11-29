import { describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { QuickView } from "./QuickView";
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
  product?: ProductListItem | null;
  auth?: Partial<AuthContextValue>;
  cart?: Partial<CartContextValue>;
  favorites?: Partial<FavoritesContextValue>;
  showToast?: ReturnType<typeof vi.fn>;
  onClose?: ReturnType<typeof vi.fn>;
}

function renderQuickView({
  product = makeProduct(),
  auth = {},
  cart = {},
  favorites = {},
  showToast = vi.fn(),
  onClose = vi.fn(),
}: Options = {}) {
  return renderWithProviders(
    <QuickView product={product} onClose={onClose} />,
    { auth, cart, favorites, toast: { showToast } }
  );
}

describe("QuickView", () => {
  it("product === null → ничего не рендерит", () => {
    const { container } = renderQuickView({ product: null });

    expect(container).toBeEmptyDOMElement();
  });

  it("рендерит диалог: категория-заглушка, цена, статус, ссылка", () => {
    renderQuickView();

    expect(
      screen.getByRole("dialog", { name: "Куртка" })
    ).toBeInTheDocument();
    expect(screen.getByText("Без категории")).toBeInTheDocument();
    expect(screen.getByText(/1\s*999/)).toBeInTheDocument();
    expect(screen.getByText("В наличии")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Открыть карточку товара" })
    ).toHaveAttribute("href", "/products/1");
  });

  it("Escape и клик по overlay закрывают; overflow скрывается и восстанавливается", () => {
    const onClose = vi.fn();
    const { container, unmount } = renderQuickView({ onClose });

    expect(document.body.style.overflow).toBe("hidden");

    fireEvent.keyDown(document, { key: "Enter" });
    expect(onClose).not.toHaveBeenCalled();

    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);

    const overlay = container.querySelector("[class*='overlay']");
    if (overlay === null) throw new Error("overlay not found");
    fireEvent.click(overlay);
    expect(onClose).toHaveBeenCalledTimes(2);

    unmount();
    expect(document.body.style.overflow).toBe("");
  });

  it("кнопка закрытия вызывает onClose", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    renderQuickView({ onClose });

    await user.click(screen.getByRole("button", { name: "Закрыть" }));

    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("ошибка картинки → fallback с первой буквой", () => {
    renderQuickView({ product: makeProduct({ cover_url: "https://x/y.jpg" }) });

    fireEvent.error(screen.getByRole("img", { name: "Куртка" }));

    expect(screen.getByText("К")).toBeInTheDocument();
  });

  it("добавление в корзину: API + toast", async () => {
    const user = userEvent.setup();
    const addItem = vi.fn().mockResolvedValue(cartWith(1, 1));
    const showToast = vi.fn();
    renderQuickView({ cart: { addItem }, showToast });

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
    renderQuickView({ cart: { addItem } });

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
    renderQuickView({ cart: { addItem }, showToast });

    await user.click(screen.getByRole("button", { name: "В корзину" }));

    await waitFor(() =>
      expect(showToast).toHaveBeenCalledWith("add boom", "error")
    );
  });

  it("недоступный товар → 'Недоступно' и disabled", () => {
    renderQuickView({ product: makeProduct({ status: "discontinued" }) });

    expect(
      screen.getByRole("button", { name: "Недоступно" })
    ).toBeDisabled();
    expect(screen.getByText("Снят с производства")).toBeInTheDocument();
  });

  it("степпер: плюс и минус обновляют количество", async () => {
    const user = userEvent.setup();
    const updateItem = vi.fn().mockResolvedValue(cartWith(1, 3));
    renderQuickView({ cart: { cart: cartWith(1, 2), updateItem } });

    expect(
      screen.getByRole("group", { name: "Количество" })
    ).toBeInTheDocument();
    expect(screen.getByText("2")).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: "Увеличить количество" })
    );
    await waitFor(() => expect(updateItem).toHaveBeenCalledWith(1, 3));

    await user.click(
      screen.getByRole("button", { name: "Уменьшить количество" })
    );
    await waitFor(() => expect(updateItem).toHaveBeenCalledWith(1, 1));
  });

  it("уменьшение с qty=1 не вызывает API", async () => {
    const user = userEvent.setup();
    const updateItem = vi.fn();
    renderQuickView({ cart: { cart: cartWith(1, 1), updateItem } });

    await user.click(
      screen.getByRole("button", { name: "Уменьшить количество" })
    );

    expect(updateItem).not.toHaveBeenCalled();
  });

  it("ошибка обновления → error toast", async () => {
    const user = userEvent.setup();
    const showToast = vi.fn();
    const updateItem = vi.fn().mockRejectedValue(new Error("qty boom"));
    renderQuickView({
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
    renderQuickView({ cart: { cart: cartWith(1, 2), updateItem } });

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

  it("гость: избранное → toast info без toggle", async () => {
    const user = userEvent.setup();
    const showToast = vi.fn();
    const toggleFavorite = vi.fn();
    renderQuickView({ showToast, favorites: { toggleFavorite } });

    await user.click(screen.getByRole("button", { name: "В избранное" }));

    expect(showToast).toHaveBeenCalledWith(
      "Войдите, чтобы добавлять товары в избранное",
      "info"
    );
    expect(toggleFavorite).not.toHaveBeenCalled();
  });

  it("избранное: добавление success, удаление info, ошибка error", async () => {
    const user = userEvent.setup();
    const showToast = vi.fn();

    const toggleFavorite = vi.fn().mockResolvedValue(undefined);
    const first = renderQuickView({
      auth: { user: USER },
      favorites: { toggleFavorite },
      showToast,
    });
    await user.click(screen.getByRole("button", { name: "В избранное" }));
    await waitFor(() => expect(toggleFavorite).toHaveBeenCalledWith(1));
    expect(showToast).toHaveBeenCalledWith("Добавлено в избранное", "success");
    first.unmount();

    const removeToggle = vi.fn().mockResolvedValue(undefined);
    const second = renderQuickView({
      auth: { user: USER },
      favorites: { isFavorite: () => true, toggleFavorite: removeToggle },
      showToast,
    });
    await user.click(
      screen.getByRole("button", { name: "В избранном" })
    );
    await waitFor(() => expect(removeToggle).toHaveBeenCalledWith(1));
    expect(showToast).toHaveBeenCalledWith("Удалено из избранного", "info");
    second.unmount();

    const failingToggle = vi.fn().mockRejectedValue(new Error("fav boom"));
    renderQuickView({
      auth: { user: USER },
      favorites: { toggleFavorite: failingToggle },
      showToast,
    });
    await user.click(screen.getByRole("button", { name: "В избранное" }));
    await waitFor(() =>
      expect(showToast).toHaveBeenCalledWith("fav boom", "error")
    );
  });
});
