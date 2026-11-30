/** @type {import('next').NextConfig} */

// Security headers for every dashboard response (docs/SECURITY.md §7).
// The browser only talks to this origin (REST via the BFF) and to the backend's
// loopback WebSocket origin (single-use tickets). Next.js needs inline scripts
// for hydration; development additionally needs eval for fast refresh.
function backendWsOrigins() {
  const raw = (process.env.MERIDIAN_BACKEND_URL ?? "http://127.0.0.1:8000").trim();
  try {
    const url = new URL(raw);
    const scheme = url.protocol === "https:" ? "wss:" : "ws:";
    const port = url.port ? `:${url.port}` : "";
    return [`${scheme}//127.0.0.1${port}`, `${scheme}//localhost${port}`];
  } catch {
    return ["ws://127.0.0.1:8000", "ws://localhost:8000"];
  }
}

const isDev = process.env.NODE_ENV !== "production";
const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data:",
  "font-src 'self' data:",
  `connect-src 'self' ${backendWsOrigins().join(" ")}${isDev ? " ws://localhost:3000 ws://127.0.0.1:3000" : ""}`,
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

export const SECURITY_HEADERS = [
  { key: "Content-Security-Policy", value: csp },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "no-referrer" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
];

const nextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  async headers() {
    return [{ source: "/:path*", headers: SECURITY_HEADERS }];
  },
};

export default nextConfig;
