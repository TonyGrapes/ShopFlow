import { describe, expect, it, vi } from "vitest";
import { fireEvent, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { RecentlyViewedStrip } from "./RecentlyViewedStrip";
import { renderWithProviders } from "../../../test/render";
import type { ProductListItem } from "../../../types/product";

function makeProduct(
  id: number,
  overrides: Partial<ProductListItem> = {}
): ProductListItem {
  return {
    id,
    name: `Товар ${id}`,
    cost: "1999.00",
    status: "available",
    cover_url: null,
    category: null,
    ...overrides,
  };
}

describe("RecentlyViewedStrip", () => {
  it("пустой список → ничего не рендерит", () => {
    const { container } = renderWithProviders(
      <RecentlyViewedStrip
        products={[]}
        onQuickView={vi.fn()}
        onClear={vi.fn()}
      />
    );

    expect(container).toBeEmptyDOMElement();
  });

  it("рендерит заголовок, товары с обложкой, цену и очистку", async () => {
    const user = userEvent.setup();
    const onQuickView = vi.fn();
    const onClear = vi.fn();
    const product = makeProduct(1, { cover_url: "https://x/1.jpg" });
    renderWithProviders(
      <RecentlyViewedStrip
        products={[product]}
        onQuickView={onQuickView}
        onClear={onClear}
      />
    );

    expect(
      screen.getByRole("heading", { name: "Вы недавно смотрели" })
    ).toBeInTheDocument();
    const thumb = screen.getByRole("presentation");
    expect(thumb).toHaveAttribute("src", "https://x/1.jpg");
    expect(screen.getByText("Товар 1")).toBeInTheDocument();
    expect(screen.getByText(/1\s*999/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Товар 1/ }));
    expect(onQuickView).toHaveBeenCalledWith(product);

    await user.click(screen.getByRole("button", { name: "Очистить" }));
    expect(onClear).toHaveBeenCalledTimes(1);
  });

  it("без обложки рисует span-заглушку", () => {
    const { container } = renderWithProviders(
      <RecentlyViewedStrip
        products={[makeProduct(1)]}
        onQuickView={vi.fn()}
        onClear={vi.fn()}
      />
    );

    expect(screen.queryByRole("presentation")).not.toBeInTheDocument();
    expect(container.querySelectorAll("span[aria-hidden='true']")).toHaveLength(
      1
    );
  });

  it("ошибка изображения скрывает его", () => {
    renderWithProviders(
      <RecentlyViewedStrip
        products={[makeProduct(1, { cover_url: "https://x/1.jpg" })]}
        onQuickView={vi.fn()}
        onClear={vi.fn()}
      />
    );

    const thumb = screen.getByRole("presentation") as HTMLImageElement;
    fireEvent.error(thumb);

    expect(thumb.style.visibility).toBe("hidden");
  });

  it("несколько товаров рендерятся списком", () => {
    renderWithProviders(
      <RecentlyViewedStrip
        products={[makeProduct(1), makeProduct(2), makeProduct(3)]}
        onQuickView={vi.fn()}
        onClear={vi.fn()}
      />
    );

    expect(screen.getAllByRole("listitem")).toHaveLength(3);
  });
});
