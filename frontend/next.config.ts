import type { NextConfig } from "next";

// In development only, allow the chat preview host to load HMR resources.
// Set NEXT_ALLOWED_DEV_ORIGINS to a comma-separated list of exact hostnames.
const allowedDevOrigins = (process.env.NEXT_ALLOWED_DEV_ORIGINS || "")
  .split(",")
  .map((origin) => origin.trim())
  .filter(Boolean);

const nextConfig: NextConfig = {
  poweredByHeader: false,
  reactStrictMode: true,
  ...(allowedDevOrigins.length ? { allowedDevOrigins } : {}),
};

export default nextConfig;
