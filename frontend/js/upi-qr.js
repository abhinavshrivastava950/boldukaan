export function qrPath(amountPaise, note) {
  const params = new URLSearchParams({ amount_paise: String(amountPaise), note });
  return `/api/upi/qr.svg?${params}`;
}

/** The QR endpoint is scoped by the current shop cookie. Bypass the HTTP cache. */
export async function loadQr(container, path, signal) {
  try {
    const url = new URL(path, location.origin);
    if (url.origin !== location.origin || !['/api/upi/qr.svg', '/api/upi/demo-qr.svg'].includes(url.pathname)) return false;
    const response = await fetch(url, { cache: 'no-store', signal });
    if (!response.ok || !response.headers.get('content-type')?.startsWith('image/svg+xml')) return false;
    const blob = await response.blob();
    if (signal?.aborted) return false;
    const src = URL.createObjectURL(blob);
    const image = new Image();
    image.alt = 'Scan this QR code to pay by UPI';
    try {
      image.src = src;
      await image.decode();
      if (signal?.aborted) return false;
      container.replaceChildren(image);
      container.hidden = false;
      return true;
    } finally {
      URL.revokeObjectURL(src);
    }
  } catch {
    return false;
  }
}
