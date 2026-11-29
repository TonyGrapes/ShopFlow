import { describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { Pagination } from "./Pagination";
import { renderWithProviders } from "../../../test/render";

function renderPagination(
  page: number,
  totalPages: number,
  onChange = vi.fn()
) {
  renderWithProviders(
    <Pagination page={page} totalPages={totalPages} onChange={onChange} />
  );
  return onChange;
}

describe("catalog Pagination", () => {
  it.each([0, 1])("totalPages=%i → ничего не рендерит", (totalPages) => {
    const { container } = renderWithProviders(
      <Pagination page={1} totalPages={totalPages} onChange={vi.fn()} />
    );

    expect(container).toBeEmptyDOMElement();
  });

  it("мало страниц: все кнопки, aria-current и disabled-стрелки", () => {
    renderPagination(1, 5);

    for (let page = 1; page <= 5; page += 1) {
      expect(
        screen.getByRole("button", { name: `Страница ${page}` })
      ).toBeInTheDocument();
    }
    expect(
      screen.getByRole("button", { name: "Страница 1" })
    ).toHaveAttribute("aria-current", "page");
    expect(
      screen.getByRole("button", { name: "Предыдущая страница" })
    ).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Следующая страница" })
    ).toBeEnabled();
  });

  it("клики по странице и стрелкам вызывают onChange", async () => {
    const user = userEvent.setup();
    const onChange = renderPagination(2, 5);

    await user.click(screen.getByRole("button", { name: "Страница 4" }));
    expect(onChange).toHaveBeenCalledWith(4);

    await user.click(
      screen.getByRole("button", { name: "Следующая страница" })
    );
    expect(onChange).toHaveBeenCalledWith(3);

    await user.click(
      screen.getByRole("button", { name: "Предыдущая страница" })
    );
    expect(onChange).toHaveBeenCalledWith(1);
  });

  it("много страниц: эллипсисы вокруг текущей", () => {
    renderPagination(5, 10);

    expect(screen.getAllByText("…")).toHaveLength(2);
    for (const page of [1, 4, 5, 6, 10]) {
      expect(
        screen.getByRole("button", { name: `Страница ${page}` })
      ).toBeInTheDocument();
    }
    expect(
      screen.getByRole("button", { name: "Страница 5" })
    ).toHaveAttribute("aria-current", "page");
  });

  it("первая страница: нет ведущего эллипсиса", () => {
    renderPagination(1, 10);

    expect(screen.getAllByText("…")).toHaveLength(1);
    expect(
      screen.getByRole("button", { name: "Страница 2" })
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Страница 9" })
    ).not.toBeInTheDocument();
  });

  it("последняя страница: нет хвостового эллипсиса, next disabled", () => {
    renderPagination(10, 10);

    expect(screen.getAllByText("…")).toHaveLength(1);
    expect(
      screen.getByRole("button", { name: "Страница 9" })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Следующая страница" })
    ).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Страница 10" })
    ).toHaveAttribute("aria-current", "page");
  });

  it("переход на последнюю страницу из эллипсис-диапазона", async () => {
    const user = userEvent.setup();
    const onChange = renderPagination(5, 10);

    await user.click(screen.getByRole("button", { name: "Страница 10" }));

    expect(onChange).toHaveBeenCalledWith(10);
  });
});
