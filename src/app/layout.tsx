import type { Metadata, Viewport } from "next";
import { IBM_Plex_Mono, IBM_Plex_Sans_KR } from "next/font/google";

import "./globals.css";

// 글꼴 — DESIGN §3: 본문 IBM Plex Sans KR, 연도 IBM Plex Mono. 빌드 때 받아 정적 파일로 같이 내보낸다.
const plexSansKr = IBM_Plex_Sans_KR({
  weight: ["400", "500", "600", "700"],
  subsets: ["latin"],
  variable: "--font-plex-sans-kr",
  display: "swap",
});

const plexMono = IBM_Plex_Mono({
  weight: ["500", "600"],
  subsets: ["latin"],
  variable: "--font-plex-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: "수도권 철도 공사 현황 지도",
  description:
    "수도권에서 새로 만들어지는 철도·지하철 노선을 공사 중 · 확정 계획 · 구상으로 나눠 구간별 단계와 개통 목표를 지도 한 장에 보여 줍니다.",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  themeColor: "#0A0C10",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="ko" className={`${plexSansKr.variable} ${plexMono.variable}`}>
      <body>{children}</body>
    </html>
  );
}
