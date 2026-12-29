"use client";

import { useEffect, useRef } from "react";
import { usePathname } from "next/navigation";
import { API_URL } from "@/lib/config";

/**
 * Page-view beacon.
 *
 * Fires once per document load and once per in-app navigation. The backend
 * bumps a per-visitor-per-day hit counter for each request, so summing those
 * hits gives page views and counting distinct hashes gives unique visitors.
 *
 * The old version sent once per browser session (sessionStorage), which made
 * page views look like sessions and ignored client-side navigation. It also
 * set the flag before the request, so a failed beacon silently dropped the
 * session's count rather than being visible anywhere.
 *
 * The ref only suppresses React StrictMode's double-invoked effect in dev; in
 * production the effect runs once per pathname. If query strings ever become
 * part of the route identity, add useSearchParams() to the dependency/key.
 */
export function VisitBeacon() {
  const pathname = usePathname();
  const sentFor = useRef<string | null>(null);

  useEffect(() => {
    if (sentFor.current === pathname) return;
    sentFor.current = pathname;

    fetch(`${API_URL}/api/visit`, {
      method: "POST",
      keepalive: true,
      headers: {
        ...(process.env.NEXT_PUBLIC_API_KEY
          ? { "X-Tickless-Key": process.env.NEXT_PUBLIC_API_KEY }
          : {}),
      },
    }).catch(() => {
      // Analytics must never break the page. A failed beacon is not retried:
      // /api/visit is not idempotent, so retrying after an ambiguous failure
      // could double-count a page view.
    });
  }, [pathname]);

  return null;
}
