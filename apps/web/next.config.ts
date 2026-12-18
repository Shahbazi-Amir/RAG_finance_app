import path from 'node:path';
import type { NextConfig } from 'next';
const localPreview = process.env.DEPLOY_MODE === 'ip_test' && process.env.P4_LOCAL_MAC_PREVIEW === '1';
const previewDist = process.env.P4_LOCAL_PREVIEW_DIST_DIR ?? '';
const config: NextConfig = {
  ...(localPreview && /^\.next-phase4-[a-zA-Z0-9]+$/.test(previewDist) ? {distDir: previewDist} : {}),
  turbopack: { root: path.resolve(process.cwd(), '../..') },
  reactStrictMode: true,
  poweredByHeader: false,
  async rewrites() {
    const port = Number(process.env.P4_LOCAL_PREVIEW_API_PORT ?? '8080');
    return localPreview && Number.isInteger(port) && port > 0 && port <= 65535
      ? { beforeFiles: [
        { source: '/api/history/enrichment/:path*', destination: `http://127.0.0.1:${port}/v1/admin/enrichment/:path*` },
        { source: '/api/history/:path*', destination: `http://127.0.0.1:${port}/v1/:path*` },
        { source: '/api/coach/plan/tasks/:id', destination: `http://127.0.0.1:${port}/v1/actions/:id` },
        { source: '/api/coach/:path*', destination: `http://127.0.0.1:${port}/v1/coach/:path*` },
      ], afterFiles: [], fallback: [] }
      : [];
  }
};
export default config;
