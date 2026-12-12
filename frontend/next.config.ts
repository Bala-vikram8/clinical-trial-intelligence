import type { NextConfig } from "next";

const internalBackend = process.env.INTERNAL_API_BASE_URL || "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  async rewrites() {
    return [
      {
        source: "/proxy/:path*",
        destination: `${internalBackend}/:path*`,
      },
    ];
  },
};

export default nextConfig;
