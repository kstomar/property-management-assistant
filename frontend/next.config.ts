import type { NextConfig } from "next";

const backend = process.env.BACKEND_URL ?? "http://backend:8000";

const config: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  // The browser only talks to this server, so the session cookie stays on one origin.
  rewrites: async () => [{ source: "/api/:path*", destination: `${backend}/api/:path*` }],
  // Assistant replies wait for a language model.
  experimental: { proxyTimeout: 180_000 },
  headers: async () => [
    {
      source: "/:path*",
      headers: [
        { key: "Content-Security-Policy", value: "frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'" },
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "Referrer-Policy", value: "same-origin" },
      ],
    },
  ],
};

export default config;
