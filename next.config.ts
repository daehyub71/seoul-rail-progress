import type { NextConfig } from "next";

// 서버 없이 정적 파일로 내보낸다 (SPEC N1).
const nextConfig: NextConfig = {
  output: "export",
};

export default nextConfig;
