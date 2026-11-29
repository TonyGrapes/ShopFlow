import { describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { AddToCartButton } from "./AddToCartButton";
import { renderWithProviders } from "../test/render";
import type { CartContextValue } from "../context/cartContext";
import type { CartResponse } from "../types/cart";

function cartWith(totalItems: number): CartResponse {
  return {
    items: [],
    total_items: totalItems,
    total_cost: "0.00",
    hidden_items_count: 0,
  };
}

function renderButton({
  available = true,
  cart = {},
  showToast = vi.fn(),
  className,
}: {
  available?: boolean;
  cart?: Partial<CartContextValue>;
  showToast?: ReturnType<typeof vi.fn>;
  className?: string;
} = {}) {
  return renderWithProviders(
    <AddToCartButton
      productId={7}
      available={available}
      className={className}
    />,
    { cart, toast: { showToast } }
  );
}

describe("AddToCartButton", () => {
  it("добавляет товар и показывает toast с количеством", async () => {
    const user = userEvent.setup();
    const addItem = vi.fn().mockResolvedValue(cartWith(4));
    const showToast = vi.fn();
    renderButton({ cart: { addItem }, showToast });

    await user.click(screen.getByRole("button", { name: "В корзину" }));

    await waitFor(() => expect(addItem).toHaveBeenCalledWith(7, 1));
    expect(showToast).toHaveBeenCalledWith(
      "Товар добавлен. В корзине: 4",
      "success"
    );
    expect(screen.getByRole("button", { name: "В корзину" })).toBeEnabled();
  });

  it("во время добавления показывает 'Добавляем...' и disabled", async () => {
    const user = userEvent.setup();
    let resolveAdd: (value: CartResponse) => void = () => undefined;
    const addItem = vi.fn(
      () =>
        new Promise<CartResponse>((resolve) => {
          resolveAdd = resolve;
        })
    );
    renderButton({ cart: { addItem } });

    await user.click(screen.getByRole("button", { name: "В корзину" }));

    expect(
      screen.getByRole("button", { name: "Добавляем..." })
    ).toBeDisabled();

    resolveAdd(cartWith(1));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "В корзину" })).toBeEnabled()
    );
  });

  it("ошибка добавления → error-toast", async () => {
    const user = userEvent.setup();
    const addItem = vi.fn().mockRejectedValue(new Error("cart boom"));
    const showToast = vi.fn();
    renderButton({ cart: { addItem }, showToast });

    await user.click(screen.getByRole("button", { name: "В корзину" }));

    await waitFor(() =>
      expect(showToast).toHaveBeenCalledWith("cart boom", "error")
    );
  });

  it("недоступный товар: 'Нет в наличии', disabled, без вызова API", async () => {
    const user = userEvent.setup();
    const addItem = vi.fn();
    renderButton({ available: false, cart: { addItem } });

    const button = screen.getByRole("button", { name: "Нет в наличии" });
    expect(button).toBeDisabled();

    await user.click(button);
    expect(addItem).not.toHaveBeenCalled();
  });

  it("применяет кастомный className", () => {
    renderButton({ className: "my-btn" });

    expect(screen.getByRole("button", { name: "В корзину" })).toHaveClass(
      "my-btn"
    );
  });
});
