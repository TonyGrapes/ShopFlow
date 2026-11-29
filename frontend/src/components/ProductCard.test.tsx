import { describe, expect, it } from "vitest";
import { screen } from "@testing-library/react";

import { ProductCard } from "./ProductCard";
import { ProductGrid } from "./ProductGrid";
import { renderWithProviders } from "../test/render";
import type { ProductListItem } from "../types/product";

function makeProduct(
  id: number,
  overrides: Partial<ProductListItem> = {}
): ProductListItem {
  return {
    id,
    name: `Товар ${id}`,
    cost: "1234.00",
    status: "available",
    cover_url: null,
    category: null,
    ...overrides,
  };
}

describe("ProductCard", () => {
  it("рендерит обложку, цену, статус и ссылку на товар", () => {
    renderWithProviders(
      <ProductCard
        product={makeProduct(1, {
          cover_url: "https://cdn.example.com/p1.jpg",
          cost: "1234.00",
        })}
      />
    );

    expect(screen.getByRole("img", { name: "Товар 1" })).toHaveAttribute(
      "src",
      "https://cdn.example.com/p1.jpg"
    );
    expect(screen.getByRole("link")).toHaveAttribute("href", "/products/1");
    expect(screen.getByText(/1\s*234,00/)).toBeInTheDocument();
    expect(screen.getByText("В наличии")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "В корзину" })).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "В избранное" })
    ).toBeInTheDocument();
  });

  it("без обложки и со снятым статусом: placeholder и 'Нет в наличии'", () => {
    renderWithProviders(
      <ProductCard
        product={makeProduct(2, {
          cover_url: null,
          status: "discontinued",
        })}
      />
    );

    expect(screen.getByText("Нет изображения")).toBeInTheDocument();
    expect(screen.getByText("Снят с производства")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Нет в наличии" })
    ).toBeDisabled();
  });
});

describe("ProductGrid", () => {
  it("пустой список → пустая сетка", () => {
    const { container } = renderWithProviders(<ProductGrid products={[]} />);

    expect(container.querySelector(".product-grid")).toBeEmptyDOMElement();
  });

  it("рендерит карточку на каждый товар", () => {
    renderWithProviders(
      <ProductGrid
        products={[makeProduct(1), makeProduct(2), makeProduct(3)]}
      />
    );

    expect(screen.getAllByRole("article")).toHaveLength(3);
    expect(screen.getByText("Товар 2")).toBeInTheDocument();
  });
});
