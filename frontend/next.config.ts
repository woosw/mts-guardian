import type { NextConfig } from "next";

// 브라우저는 /api/* 만 부른다. Next 서버가 백엔드로 넘긴다 (CORS 불필요, 백엔드 주소 비공개).
const backend = process.env.BACKEND_URL ?? "http://localhost:8000";

const config: NextConfig = {
  output: "standalone",
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/:path*` }];
  },
};

export default config;
