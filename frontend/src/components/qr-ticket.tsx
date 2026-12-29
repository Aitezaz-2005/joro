import { QRCodeSVG } from "qrcode.react";

import { cn } from "@/lib/utils";

/**
 * Draws a ticket token as a QR code. The encoded value is the token only.
 * The token is held in memory by the caller. This component never writes it
 * to storage and never logs it.
 */
export function QrTicket({
  token,
  size = 224,
  className,
  title = "Ticket QR code",
}: {
  token: string;
  size?: number;
  className?: string;
  title?: string;
}) {
  return (
    <div className={cn("inline-block rounded-md bg-white p-3", className)}>
      <QRCodeSVG value={token} level="M" size={size} title={title} marginSize={0} />
    </div>
  );
}
