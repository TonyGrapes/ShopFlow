import { describe, expect, it } from "vitest";
import { screen } from "@testing-library/react";
import { Route, Routes, useLocation } from "react-router-dom";

import { RequireAuth } from "./RequireAuth";
import { renderWithProviders } from "../../test/render";
import type { AuthContextValue } from "../../context/authContext";
import type { UserResponse } from "../../types/auth";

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
      {location.pathname}
      {location.search}|{from}
    </div>
  );
}

function renderGuard(auth: Partial<AuthContextValue>) {
  return renderWithProviders(
    <Routes>
      <Route
        path="/secret"
        element={
          <RequireAuth>
            <div>secret content</div>
          </RequireAuth>
        }
      />
      <Route path="/login" element={<LocationProbe />} />
    </Routes>,
    { route: "/secret?tab=2", auth }
  );
}

describe("RequireAuth", () => {
  it("loading → LoadingState", () => {
    renderGuard({ loading: true, user: null });

    expect(screen.getByText("Загрузка...")).toBeInTheDocument();
    expect(screen.queryByText("secret content")).not.toBeInTheDocument();
  });

  it("гость → redirect на /login с from", () => {
    renderGuard({ loading: false, user: null });

    expect(screen.getByTestId("probe")).toHaveTextContent(
      "/login|/secret?tab=2"
    );
    expect(screen.queryByText("secret content")).not.toBeInTheDocument();
  });

  it("авторизованный → рендерит children", () => {
    renderGuard({ loading: false, user: USER });

    expect(screen.getByText("secret content")).toBeInTheDocument();
    expect(screen.queryByTestId("probe")).not.toBeInTheDocument();
  });
});
