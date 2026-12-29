import { act, render, waitFor } from "@testing-library/react";
import * as fc from "fast-check";
import * as React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const jsQRMock = vi.hoisted(() => vi.fn());
vi.mock("jsqr", () => ({ default: jsQRMock }));

import { createDuplicateFilter, useQrScanner, type ScannerStatus } from "./use-qr-scanner";

const nav = navigator as unknown as { mediaDevices?: unknown };
const win = window as unknown as { BarcodeDetector?: unknown };

function Harness({
  onScan,
  onStatus,
}: {
  onScan: (value: string) => void;
  onStatus?: (status: ScannerStatus) => void;
}) {
  const { videoRef, status } = useQrScanner({ onScan });
  React.useEffect(() => {
    onStatus?.(status);
  }, [status, onStatus]);
  return <video ref={videoRef} data-testid="video" />;
}

function makeStream() {
  const track = { stop: vi.fn() };
  const stream = { getTracks: () => [track] } as unknown as MediaStream;
  return { stream, track };
}

function stubCamera(getUserMedia: () => Promise<MediaStream>) {
  Object.defineProperty(nav, "mediaDevices", {
    configurable: true,
    value: { getUserMedia },
  });
}

beforeEach(() => {
  jsQRMock.mockReset();
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
});

afterEach(() => {
  vi.restoreAllMocks();
  delete nav.mediaDevices;
  delete win.BarcodeDetector;
});

describe("useQrScanner", () => {
  it("uses BarcodeDetector when it supports qr_code", async () => {
    const { stream } = makeStream();
    stubCamera(() => Promise.resolve(stream));
    const detect = vi.fn().mockResolvedValue([{ rawValue: "native-token" }]);
    win.BarcodeDetector = class {
      static getSupportedFormats = () => Promise.resolve(["qr_code"]);
      detect = detect;
    };
    const onScan = vi.fn();
    render(<Harness onScan={onScan} />);
    await waitFor(() => expect(onScan).toHaveBeenCalledWith("native-token"));
    expect(jsQRMock).not.toHaveBeenCalled();
  });

  it("falls back to jsqr when qr_code is not supported natively", async () => {
    const { stream } = makeStream();
    stubCamera(() => Promise.resolve(stream));
    win.BarcodeDetector = class {
      static getSupportedFormats = () => Promise.resolve(["ean_13"]);
      detect = vi.fn();
    };
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
      drawImage: vi.fn(),
      getImageData: () => ({ data: new Uint8ClampedArray(4) }),
    } as unknown as CanvasRenderingContext2D);
    jsQRMock.mockReturnValue({ data: "fallback-token" });
    vi.spyOn(HTMLVideoElement.prototype, "videoWidth", "get").mockReturnValue(1);
    vi.spyOn(HTMLVideoElement.prototype, "videoHeight", "get").mockReturnValue(1);
    const onScan = vi.fn();
    render(<Harness onScan={onScan} />);
    await waitFor(() => expect(onScan).toHaveBeenCalledWith("fallback-token"));
    expect(jsQRMock).toHaveBeenCalled();
  });

  it("reports denied when camera permission is refused", async () => {
    stubCamera(() => Promise.reject(new DOMException("no", "NotAllowedError")));
    const onStatus = vi.fn();
    render(<Harness onScan={vi.fn()} onStatus={onStatus} />);
    await waitFor(() => expect(onStatus).toHaveBeenLastCalledWith("denied"));
  });

  it("reports unavailable when the camera API is missing", () => {
    const onStatus = vi.fn();
    render(<Harness onScan={vi.fn()} onStatus={onStatus} />);
    expect(onStatus).toHaveBeenLastCalledWith("unavailable");
  });

  it("reports unavailable when no camera device is found", async () => {
    stubCamera(() => Promise.reject(new DOMException("none", "NotFoundError")));
    const onStatus = vi.fn();
    render(<Harness onScan={vi.fn()} onStatus={onStatus} />);
    await waitFor(() => expect(onStatus).toHaveBeenLastCalledWith("unavailable"));
  });

  it("stops camera tracks on unmount", async () => {
    const { stream, track } = makeStream();
    stubCamera(() => Promise.resolve(stream));
    const onStatus = vi.fn();
    const { unmount } = render(<Harness onScan={vi.fn()} onStatus={onStatus} />);
    await waitFor(() => expect(onStatus).toHaveBeenLastCalledWith("scanning"));
    act(() => unmount());
    expect(track.stop).toHaveBeenCalled();
  });
});

describe("createDuplicateFilter", () => {
  it("**Validates: Requirements 23.3, 23.4** reports the same token once inside 3 seconds", () => {
    fc.assert(
      fc.property(
        fc.string({ minLength: 1 }),
        fc.array(fc.integer({ min: 0, max: 2999 }), { minLength: 1, maxLength: 20 }),
        (token, offsets) => {
          const filter = createDuplicateFilter();
          expect(filter.accept(token, 1000)).toBe(true);
          for (const offset of offsets) {
            expect(filter.accept(token, 1000 + offset)).toBe(false);
          }
        },
      ),
    );
  });

  it("accepts the same token again after the window and different tokens immediately", () => {
    const filter = createDuplicateFilter();
    expect(filter.accept("a", 0)).toBe(true);
    expect(filter.accept("b", 10)).toBe(true);
    expect(filter.accept("b", 3010)).toBe(true);
  });
});
