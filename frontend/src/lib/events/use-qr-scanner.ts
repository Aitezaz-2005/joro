import jsQR from "jsqr";
import * as React from "react";

export type ScannerStatus = "starting" | "scanning" | "denied" | "unavailable";

/** Same token is ignored for this long after it was last accepted. */
export const DUPLICATE_WINDOW_MS = 3000;

/**
 * Remembers the last accepted token and when. `accept` returns false when the
 * same token arrives again inside the window.
 */
export function createDuplicateFilter(windowMs: number = DUPLICATE_WINDOW_MS) {
  let lastToken: string | null = null;
  let lastAt = 0;
  return {
    accept(token: string, now: number): boolean {
      if (token === lastToken && now - lastAt < windowMs) return false;
      lastToken = token;
      lastAt = now;
      return true;
    },
  };
}

interface DetectedBarcode {
  rawValue: string;
}
interface BarcodeDetectorLike {
  detect(source: CanvasImageSource): Promise<DetectedBarcode[]>;
}
interface BarcodeDetectorCtor {
  new (options?: { formats?: string[] }): BarcodeDetectorLike;
  getSupportedFormats?: () => Promise<string[]>;
}

async function createNativeDetector(): Promise<BarcodeDetectorLike | null> {
  const Ctor = (window as unknown as { BarcodeDetector?: BarcodeDetectorCtor }).BarcodeDetector;
  if (!Ctor) return null;
  try {
    const formats = (await Ctor.getSupportedFormats?.()) ?? ["qr_code"];
    if (!formats.includes("qr_code")) return null;
    return new Ctor({ formats: ["qr_code"] });
  } catch {
    return null;
  }
}

function cameraSupported(): boolean {
  return typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia;
}

export interface UseQrScannerOptions {
  /** Called with the decoded text. The token is never logged or stored here. */
  onScan: (value: string) => void;
  enabled?: boolean;
}

export function useQrScanner({ onScan, enabled = true }: UseQrScannerOptions) {
  const videoRef = React.useRef<HTMLVideoElement | null>(null);
  const [status, setStatus] = React.useState<ScannerStatus>(() =>
    cameraSupported() ? "starting" : "unavailable",
  );
  const onScanRef = React.useRef(onScan);
  React.useEffect(() => {
    onScanRef.current = onScan;
  }, [onScan]);

  React.useEffect(() => {
    if (!enabled) return;
    if (!cameraSupported()) return;

    let cancelled = false;
    let stream: MediaStream | null = null;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const filter = createDuplicateFilter();
    const canvas = document.createElement("canvas");

    const stop = () => {
      if (timer !== null) clearTimeout(timer);
      timer = null;
      stream?.getTracks().forEach((track) => track.stop());
      stream = null;
      const video = videoRef.current;
      if (video) video.srcObject = null;
    };

    const start = async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: { ideal: "environment" } },
          audio: false,
        });
      } catch (error) {
        if (cancelled) return;
        const name = error instanceof DOMException ? error.name : "";
        setStatus(
          name === "NotAllowedError" || name === "SecurityError" ? "denied" : "unavailable",
        );
        return;
      }
      if (cancelled) {
        stop();
        return;
      }
      const video = videoRef.current;
      if (!video) {
        stop();
        setStatus("unavailable");
        return;
      }
      video.srcObject = stream;
      try {
        await video.play();
      } catch {
        if (!cancelled) {
          stop();
          setStatus("unavailable");
        }
        return;
      }
      if (cancelled) {
        stop();
        return;
      }
      const native = await createNativeDetector();
      if (cancelled) {
        stop();
        return;
      }
      setStatus("scanning");

      const decode = async (): Promise<string | null> => {
        if (native) {
          const codes = await native.detect(video);
          return codes[0]?.rawValue ?? null;
        }
        const width = video.videoWidth;
        const height = video.videoHeight;
        if (!width || !height) return null;
        canvas.width = width;
        canvas.height = height;
        const ctx = canvas.getContext("2d", { willReadFrequently: true });
        if (!ctx) return null;
        ctx.drawImage(video, 0, 0, width, height);
        const image = ctx.getImageData(0, 0, width, height);
        return jsQR(image.data, width, height, { inversionAttempts: "dontInvert" })?.data ?? null;
      };

      const tick = async () => {
        if (cancelled) return;
        try {
          const value = await decode();
          if (!cancelled && value && filter.accept(value, Date.now())) {
            onScanRef.current(value);
          }
        } catch {
          // A failed frame is skipped. Never log the frame or the value.
        }
        if (!cancelled) timer = setTimeout(() => void tick(), 200);
      };
      void tick();
    };

    void start();
    return () => {
      cancelled = true;
      stop();
    };
  }, [enabled]);

  return { videoRef, status };
}
