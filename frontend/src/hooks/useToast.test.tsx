import { afterEach, describe, expect, it, vi } from "vitest";
import { render } from "@testing-library/react";

import { useToast } from "./useToast";

function BrokenConsumer() {
  useToast();
  return null;
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("useToast", () => {
  it("бросает ошибку вне ToastProvider", () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);

    expect(() => render(<BrokenConsumer />)).toThrow(
      "useToast must be used within ToastProvider"
    );
  });
});
