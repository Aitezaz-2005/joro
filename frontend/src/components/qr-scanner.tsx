import * as React from "react";

import { useQrScanner } from "@/lib/events/use-qr-scanner";
import { cn } from "@/lib/utils";

export interface QrScannerProps {
  onScan: (value: string) => void;
  /** Pause the camera, for example while a scan request is running. */
  enabled?: boolean;
  /** Called when the camera is denied or missing so the page can show the manual form. */
  onFallback?: (reason: "denied" | "unavailable") => void;
  className?: string;
}

/** Camera preview that reports decoded QR text. Shows a fallback message when no camera is usable. */
export function QrScanner({ onScan, enabled = true, onFallback, className }: QrScannerProps) {
  const { videoRef, status } = useQrScanner({ onScan, enabled });

  const reportedRef = React.useRef<string | null>(null);
  React.useEffect(() => {
    if ((status === "denied" || status === "unavailable") && reportedRef.current !== status) {
      reportedRef.current = status;
      onFallback?.(status);
    }
  }, [status, onFallback]);

  if (status === "denied" || status === "unavailable") {
    return (
      <div
        role="status"
        className={cn("rounded-md border border-outline-variant p-4 text-sm", className)}
      >
        {status === "denied"
          ? "Camera access was denied. Enter the ticket code by hand below."
          : "No usable camera was found. Enter the ticket code by hand below."}
      </div>
    );
  }

  return (
    <div className={cn("overflow-hidden rounded-md bg-black", className)}>
      <video
        ref={videoRef}
        muted
        playsInline
        aria-label="Camera preview for scanning ticket QR codes"
        className="aspect-square w-full object-cover"
      />
      <p className="sr-only" role="status">
        {status === "starting" ? "Starting camera" : "Scanning"}
      </p>
    </div>
  );
}
