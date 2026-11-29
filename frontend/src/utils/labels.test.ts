import { describe, expect, it } from "vitest";

import {
  orderStatusLabel,
  paymentMethodLabel,
  paymentStatusLabel,
  productStatusLabel,
  roleLabel,
  userStatusLabel,
} from "./labels";
import type { PaymentMethod } from "../types/payment";

describe("paymentMethodLabel", () => {
  it.each<[PaymentMethod, string]>([
    ["card", "Банковская карта"],
    ["bank_transfer", "Банковский перевод"],
    ["crypto", "Криптовалюта"],
    ["cash", "Наличные"],
  ])("%s → %s", (method, label) => {
    expect(paymentMethodLabel(method)).toBe(label);
  });

  it("неизвестный метод → возвращает как есть", () => {
    expect(paymentMethodLabel("bitcoin" as PaymentMethod)).toBe("bitcoin");
  });
});

describe("roleLabel / userStatusLabel", () => {
  it("переводит известные роли и статусы", () => {
    expect(roleLabel("customer")).toBe("Клиент");
    expect(roleLabel("moderator")).toBe("Модератор");
    expect(roleLabel("admin")).toBe("Админ");
    expect(roleLabel("seller")).toBe("Продавец");
    expect(userStatusLabel("active")).toBe("Активен");
    expect(userStatusLabel("banned")).toBe("Забанен");
    expect(userStatusLabel("pending")).toBe("Ожидает");
  });

  it("неизвестные значения возвращает как есть", () => {
    expect(roleLabel("guest")).toBe("guest");
    expect(userStatusLabel("deleted")).toBe("deleted");
  });
});

describe("status labels: неизвестное значение", () => {
  it("возвращает исходную строку", () => {
    expect(productStatusLabel("unknown" as never)).toBe("unknown");
    expect(orderStatusLabel("unknown" as never)).toBe("unknown");
    expect(paymentStatusLabel("unknown" as never)).toBe("unknown");
  });
});
