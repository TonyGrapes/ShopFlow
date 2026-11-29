import { beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";

import { FavoriteButton } from "./FavoriteButton";
import { renderWithProviders } from "../test/render";
import type { AuthContextValue } from "../context/authContext";
import type { FavoritesContextValue } from "../context/favoritesContext";
import type { UserResponse } from "../types/auth";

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

function LocationProbe() {
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? "-";
  return (
    <div data-testid="probe">
      {location.pathname}|{from}
    </div>
  );
}

function renderButton({
  auth = {},
  favorites = {},
  showToast = vi.fn(),
  className,
}: {
  auth?: Partial<AuthContextValue>;
  favorites?: Partial<FavoritesContextValue>;
  showToast?: ReturnType<typeof vi.fn>;
  className?: string;
} = {}) {
  return renderWithProviders(
    <Routes>
      <Route
        path="*"
        element={
          <>
            <FavoriteButton productId={7} className={className} />
            <LocationProbe />
          </>
        }
      />
    </Routes>,
    {
      route: "/catalog?page=2",
      auth,
      favorites,
      toast: { showToast },
    }
  );
}

beforeEach(() => {
  window.history.pushState({}, "", "/catalog?page=2");
});

describe("FavoriteButton", () => {
  it("гость: toast info и redirect на /login с from", async () => {
    const user = userEvent.setup();
    const showToast = vi.fn();
    const toggleFavorite = vi.fn();
    renderButton({ showToast, favorites: { toggleFavorite } });

    await user.click(screen.getByRole("button", { name: "В избранное" }));

    expect(showToast).toHaveBeenCalledWith(
      "Войдите, чтобы добавить товар в избранное",
      "info"
    );
    expect(screen.getByTestId("probe")).toHaveTextContent(
      "/login|/catalog?page=2"
    );
    expect(toggleFavorite).not.toHaveBeenCalled();
  });

  it("авторизованный: вызывает toggleFavorite", async () => {
    const user = userEvent.setup();
    const toggleFavorite = vi.fn().mockResolvedValue(undefined);
    renderButton({ auth: { user: USER }, favorites: { toggleFavorite } });

    await user.click(screen.getByRole("button", { name: "В избранное" }));

    await waitFor(() => expect(toggleFavorite).toHaveBeenCalledWith(7));
  });

  it("ошибка toggleFavorite → error-toast", async () => {
    const user = userEvent.setup();
    const showToast = vi.fn();
    const toggleFavorite = vi.fn().mockRejectedValue(new Error("fav boom"));
    renderButton({
      auth: { user: USER },
      favorites: { toggleFavorite },
      showToast,
    });

    await user.click(screen.getByRole("button", { name: "В избранное" }));

    await waitFor(() =>
      expect(showToast).toHaveBeenCalledWith("fav boom", "error")
    );
  });

  it("уже в избранном: active-класс, aria-pressed и кастомный class", () => {
    renderButton({
      auth: { user: USER },
      favorites: { isFavorite: () => true },
      className: "extra",
    });

    const button = screen.getByRole("button", { name: "В избранном" });
    expect(button).toHaveClass(
      "favorite-button",
      "favorite-button--active",
      "extra"
    );
    expect(button).toHaveAttribute("aria-pressed", "true");
  });

  it("pending → '...' и disabled", () => {
    renderButton({
      auth: { user: USER },
      favorites: { isPending: () => true },
    });

    expect(screen.getByRole("button", { name: "..." })).toBeDisabled();
  });
});
