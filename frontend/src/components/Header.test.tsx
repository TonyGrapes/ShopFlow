import { describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";

import { Header } from "./Header";
import { renderWithProviders } from "../test/render";
import type { AuthContextValue } from "../context/authContext";
import type { CartContextValue } from "../context/cartContext";
import type { FavoritesContextValue } from "../context/favoritesContext";
import type { FavoriteResponse } from "../types/favorite";
import type { UserResponse, UserRole } from "../types/auth";

function makeUser(role: UserRole = "customer"): UserResponse {
  return {
    public_id: `u-${role}`,
    email: `${role}@example.com`,
    first_name: "Ann",
    last_name: "Lee",
    phone_number: "+7 999 000-00-00",
    role,
    status: "active",
    is_email_verified: true,
    created_at: "2026-01-01T00:00:00Z",
  };
}

function makeFavorite(productId: number): FavoriteResponse {
  return {
    id: productId,
    product_id: productId,
    product_name: `Товар ${productId}`,
    cover_url: null,
    cost: "100.00",
    status: "active",
    created_at: "2026-01-01T00:00:00Z",
  };
}

function LocationProbe() {
  const location = useLocation();
  return <div data-testid="path">{location.pathname}</div>;
}

function Shell() {
  return (
    <>
      <Header />
      <LocationProbe />
    </>
  );
}

interface Options {
  route?: string;
  auth?: Partial<AuthContextValue>;
  cart?: Partial<CartContextValue>;
  favorites?: Partial<FavoritesContextValue>;
  showToast?: ReturnType<typeof vi.fn>;
}

function renderHeader({
  route = "/",
  auth = {},
  cart = {},
  favorites = {},
  showToast = vi.fn(),
}: Options = {}) {
  return renderWithProviders(
    <Routes>
      <Route path="*" element={<Shell />} />
    </Routes>,
    {
      route,
      auth,
      cart,
      favorites,
      toast: { showToast },
    }
  );
}

describe("Header", () => {
  it("гость: каталог, корзина, вход/регистрация без приватных ссылок", () => {
    renderHeader({ cart: { totalItems: 0 } });

    expect(screen.getByRole("link", { name: "ShopFlow" })).toHaveAttribute(
      "href",
      "/"
    );
    expect(screen.getByRole("link", { name: "Каталог" })).toHaveClass(
      "nav__link--active"
    );
    expect(screen.getByRole("link", { name: "Корзина" })).toHaveAttribute(
      "href",
      "/cart"
    );
    expect(screen.getByRole("link", { name: "Войти" })).toHaveAttribute(
      "href",
      "/login"
    );
    expect(screen.getByRole("link", { name: "Регистрация" })).toHaveAttribute(
      "href",
      "/register"
    );
    expect(
      screen.queryByRole("link", { name: "Избранное" })
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Выйти" })).not.toBeInTheDocument();
  });

  it("loading → заглушка вместо действий", () => {
    renderHeader({ auth: { loading: true } });

    expect(screen.getByText("Загрузка...")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Войти" })).not.toBeInTheDocument();
  });

  it("авторизованный: имя, бейджи и приватные ссылки", () => {
    renderHeader({
      auth: { user: makeUser() },
      cart: { totalItems: 3 },
      favorites: { favorites: [makeFavorite(1), makeFavorite(2)] },
    });

    expect(screen.getByText("Ann")).toBeInTheDocument();
    expect(
      within(screen.getByRole("link", { name: /Корзина/ })).getByText("3")
    ).toBeInTheDocument();
    expect(
      within(screen.getByRole("link", { name: /Избранное/ })).getByText("2")
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /^Избранное/ })
    ).toHaveAttribute("href", "/favorites");
    for (const name of ["Заказы", "Профиль", "Адреса"]) {
      expect(screen.getByRole("link", { name })).toBeInTheDocument();
    }
    expect(
      screen.queryByRole("link", { name: "Админка" })
    ).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Выйти" })).toBeInTheDocument();
  });

  it("бейдж корзины ограничен 99+, пустые бейджи не рендерятся", () => {
    renderHeader({
      auth: { user: makeUser() },
      cart: { totalItems: 150 },
      favorites: { favorites: [] },
    });

    expect(
      within(screen.getByRole("link", { name: /Корзина/ })).getByText("99+")
    ).toBeInTheDocument();
    expect(
      within(screen.getByRole("link", { name: "Избранное" })).queryByText(
        /^\d+$/
      )
    ).not.toBeInTheDocument();
  });

  it.each<UserRole>(["admin", "moderator"])(
    "%s видит ссылку в админку",
    (role) => {
      renderHeader({ auth: { user: makeUser(role) } });

      expect(screen.getByRole("link", { name: "Админка" })).toHaveAttribute(
        "href",
        "/admin"
      );
    }
  );

  it("logout: toast success и переход на /", async () => {
    const user = userEvent.setup();
    const logout = vi.fn().mockResolvedValue(undefined);
    const showToast = vi.fn();
    renderHeader({
      route: "/cart",
      auth: { user: makeUser(), logout },
      showToast,
    });

    await user.click(screen.getByRole("button", { name: "Выйти" }));

    await waitFor(() => expect(logout).toHaveBeenCalledTimes(1));
    expect(showToast).toHaveBeenCalledWith("Вы вышли из аккаунта", "success");
    expect(screen.getByTestId("path")).toHaveTextContent("/");
    expect(screen.getByRole("button", { name: "Выйти" })).toBeInTheDocument();
  });

  it("во время logout кнопка disabled", async () => {
    const user = userEvent.setup();
    let resolveLogout: (value: void) => void = () => undefined;
    const logout = vi.fn(
      () =>
        new Promise<void>((resolve) => {
          resolveLogout = resolve;
        })
    );
    renderHeader({ auth: { user: makeUser(), logout } });

    await user.click(screen.getByRole("button", { name: "Выйти" }));

    expect(
      screen.getByRole("button", { name: "Выход..." })
    ).toBeDisabled();

    resolveLogout();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Выйти" })).toBeEnabled()
    );
  });

  it("active-класс следует за текущим маршрутом", () => {
    renderHeader({ route: "/cart", auth: { user: makeUser() } });

    expect(screen.getByRole("link", { name: "Корзина" })).toHaveClass(
      "nav__link--active"
    );
    expect(screen.getByRole("link", { name: "Каталог" })).not.toHaveClass(
      "nav__link--active"
    );
  });
});
