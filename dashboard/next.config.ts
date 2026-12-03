import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  poweredByHeader: false,
  reactStrictMode: true,
  agentRules: false,
  experimental: {
    // Keep `next dev` from writing managed upgrade notes into the tree.
    agentUpgrade: false,
  },
};

export default nextConfig;
