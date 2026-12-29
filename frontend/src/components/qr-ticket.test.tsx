import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("qrcode.react", () => ({
  QRCodeSVG: ({ value, title }: { value: string; title?: string }) => (
    <svg data-testid="qr" data-value={value} aria-label={title} />
  ),
}));

import { QrTicket } from "./qr-ticket";

const TOKEN = "opaque-ticket-token-ABC123";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  localStorage.clear();
  sessionStorage.clear();
});

describe("QrTicket", () => {
  it("encodes exactly the token as the QR payload", () => {
    const { getByTestId } = render(<QrTicket token={TOKEN} />);
    expect(getByTestId("qr").getAttribute("data-value")).toBe(TOKEN);
  });

  it("does not write the token to storage, cookies, or the console", () => {
    const spies = (["log", "info", "warn", "error", "debug"] as const).map((m) =>
      vi.spyOn(console, m).mockImplementation(() => undefined),
    );
    render(<QrTicket token={TOKEN} />);
    expect(JSON.stringify({ ...localStorage })).not.toContain(TOKEN);
    expect(JSON.stringify({ ...sessionStorage })).not.toContain(TOKEN);
    expect(document.cookie).not.toContain(TOKEN);
    for (const spy of spies) expect(spy).not.toHaveBeenCalled();
  });

  it("leaves no token in the DOM after unmount", () => {
    const { unmount } = render(<QrTicket token={TOKEN} />);
    unmount();
    expect(document.body.innerHTML).not.toContain(TOKEN);
  });
});
