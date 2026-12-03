import type { NextConfig } from "next";

const isGitHubPages = process.env.GITHUB_PAGES === "true";
const apiServerUrl = process.env.API_SERVER_URL || "http://localhost:8000";

const nextConfig: NextConfig = {
  ...(isGitHubPages
    ? {
        output: "export" as const,
        basePath: "/ai-document-chatbot",
        assetPrefix: "/ai-document-chatbot/",
      }
    : {
        async rewrites() {
          return [
            {
              source: "/api/:path*",
              destination: `${apiServerUrl}/api/:path*`,
            },
          ];
        },
      }
  ),
  cacheComponents: !isGitHubPages,
  partialPrefetching: !isGitHubPages,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
