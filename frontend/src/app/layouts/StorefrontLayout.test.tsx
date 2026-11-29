import { describe, expect, it } from "vitest";
import { screen } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";

import { StorefrontLayout } from "./StorefrontLayout";
import { renderWithProviders } from "../../test/render";

describe("StorefrontLayout", () => {
  it("рендерит Header, main с Outlet и ToastContainer", () => {
    renderWithProviders(
      <Routes>
        <Route element={<StorefrontLayout />}>
          <Route index element={<div>store child</div>} />
        </Route>
      </Routes>,
      { route: "/" }
    );

    expect(screen.getByRole("link", { name: "ShopFlow" })).toHaveAttribute(
      "href",
      "/"
    );
    expect(
      screen.getByRole("navigation", { name: "Основная навигация" })
    ).toBeInTheDocument();
    expect(screen.getByRole("main")).toHaveTextContent("store child");
    expect(
      screen.getByRole("link", { name: "Регистрация" })
    ).toHaveAttribute("href", "/register");
  });
});
