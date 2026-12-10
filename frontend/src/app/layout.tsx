import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "./globals.css";
import { ThemeProvider } from "@/components/ThemeProvider";
import { LiveStudioProvider } from "@/components/LiveStudioContext";
import { AppShell } from "@/components/layout/AppShell";
import { ToastProvider } from "@/components/ui/ToastProvider";

const inter = Inter({ subsets: ["latin"], display: "swap" });

export const metadata: Metadata = {
  title: "SceneHunter AI — Media Extraction Studio",
  description:
    "AI character detection, sequential episode scanning, media library, and reel compilation studio",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" data-theme="light">
      <body className={`${inter.className} antialiased`}>
        <ThemeProvider>
          <ToastProvider>
            <LiveStudioProvider>
              <AppShell>{children}</AppShell>
            </LiveStudioProvider>
          </ToastProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
