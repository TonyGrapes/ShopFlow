import { describe, expect, it } from "vitest";
import { screen } from "@testing-library/react";

import { StatusBadge } from "./StatusBadge";
import { renderWithProviders } from "../test/render";
import type { OrderStatus } from "../types/order";
import type { PaymentStatus } from "../types/payment";
import type { ProductStatus } from "../types/product";

describe("StatusBadge", () => {
  it.each<[OrderStatus, string]>([
    ["pending", "Ожидает оплаты"],
    ["paid", "Оплачен"],
    ["shipped", "Отправлен"],
    ["delivered", "Доставлен"],
    ["canceled", "Отменён"],
  ])("order %s → %s", (status, label) => {
    renderWithProviders(<StatusBadge kind="order" status={status} />);

    expect(screen.getByText(label)).toHaveClass(`badge--${status}`);
  });

  it.each<[PaymentStatus, string]>([
    ["pending", "Ожидает"],
    ["completed", "Завершён"],
    ["failed", "Ошибка"],
    ["refunded", "Возврат"],
  ])("payment %s → %s", (status, label) => {
    renderWithProviders(<StatusBadge kind="payment" status={status} />);

    expect(screen.getByText(label)).toHaveClass(`badge--${status}`);
  });

  it.each<[ProductStatus, string]>([
    ["available", "В наличии"],
    ["out_of_stock", "Нет в наличии"],
    ["discontinued", "Снят с производства"],
  ])("product %s → %s", (status, label) => {
    renderWithProviders(<StatusBadge kind="product" status={status} />);

    expect(screen.getByText(label)).toHaveClass(`badge--${status}`);
  });
});
