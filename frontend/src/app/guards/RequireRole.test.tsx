import { describe, expect, it } from "vitest";
import { screen } from "@testing-library/react";
import { Route, Routes, useLocation } from "react-router-dom";

import { RequireRole } from "./RequireRole";
import { renderWithProviders } from "../../test/render";
import type { AuthContextValue } from "../../context/authContext";
import type { UserResponse, UserRole } from "../../types/auth";

function makeUser(role: UserRole): UserResponse {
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

function LocationProbe() {
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? "-";
  return (
    <div data-testid="probe">
      {location.pathname}
      {location.search}|{from}
    </div>
  );
}

function renderGuard(
  auth: Partial<AuthContextValue>,
  roles: UserRole[] = ["admin", "moderator"]
) {
  return renderWithProviders(
    <Routes>
      <Route
        path="/admin"
        element={
          <RequireRole roles={roles}>
            <div>admin content</div>
          </RequireRole>
        }
      />
      <Route path="/login" element={<LocationProbe />} />
      <Route path="/" element={<LocationProbe />} />
    </Routes>,
    { route: "/admin?tab=orders", auth }
  );
}

describe("RequireRole", () => {
  it("loading → LoadingState", () => {
    renderGuard({ loading: true, user: null });

    expect(screen.getByText("Загрузка...")).toBeInTheDocument();
    expect(screen.queryByText("admin content")).not.toBeInTheDocument();
  });

  it("гость → redirect на /login с from", () => {
    renderGuard({ loading: false, user: null });

    expect(screen.getByTestId("probe")).toHaveTextContent(
      "/login|/admin?tab=orders"
    );
  });

  it("роль не подходит → redirect на /", () => {
    renderGuard({ loading: false, user: makeUser("customer") });

    expect(screen.getByTestId("probe")).toHaveTextContent("/|-");
    expect(screen.queryByText("admin content")).not.toBeInTheDocument();
  });

  it("admin → рендерит children", () => {
    renderGuard({ loading: false, user: makeUser("admin") });

    expect(screen.getByText("admin content")).toBeInTheDocument();
  });

  it("moderator → рендерит children", () => {
    renderGuard({ loading: false, user: makeUser("moderator") });

    expect(screen.getByText("admin content")).toBeInTheDocument();
  });

  it("пустой список ролей → даже admin получает redirect", () => {
    renderGuard({ loading: false, user: makeUser("admin") }, []);

    expect(screen.getByTestId("probe")).toHaveTextContent("/|-");
  });
});
