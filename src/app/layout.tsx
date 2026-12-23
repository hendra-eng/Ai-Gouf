import React from 'react';
import type { Metadata, Viewport } from 'next';
import { Plus_Jakarta_Sans, IBM_Plex_Mono, Cormorant_Garamond, Outfit } from 'next/font/google';
import '../styles/tailwind.css';
import '../styles/index.css';
import '../styles/zafeb-data-tables.css';
import '../styles/zafeb-dropdowns.css';
import { Toaster } from 'sonner';
import AppLayout from '@/components/AppLayout';

const plusJakartaSans = Plus_Jakarta_Sans({
  subsets: ['latin'],
  weight: ['400', '500', '600', '700', '800'],
  variable: '--font-plus-jakarta-sans',
  display: 'swap',
});

// Font serif khusus wordmark logo ZAFEB di Sidebar/Topbar (lihat .nav-wordmark & .nav-tagline di tailwind.css).
// Font wordmark "zafeb" (huruf kecil geometris: "za" tipis, "feb" tebal) sesuai logo asli.
const outfit = Outfit({
  subsets: ['latin'],
  weight: ['300', '700'],
  display: 'swap',
  variable: '--font-outfit',
});

const cormorant = Cormorant_Garamond({
  subsets: ['latin'],
  weight: ['600', '700'],
  variable: '--font-cormorant',
  display: 'swap',
});

const ibmPlexMono = IBM_Plex_Mono({
  subsets: ['latin'],
  weight: ['400', '500', '600'],
  variable: '--font-ibm-plex-mono',
  display: 'swap',
});

export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
};

export const metadata: Metadata = {
  title: 'zafeb — Enterprise Financial Intelligence Platform',
  description: 'AI-powered accounting and financial management platform for Indonesian accounting firms and corporate clients. Monitor P&L, cash flow, AR/AP, and compliance.',
  icons: {
    icon: [
      { url: '/favicon.ico', sizes: 'any' },
      { url: '/icon.png', type: 'image/png', sizes: '192x192' },
    ],
    apple: [{ url: '/apple-icon.png', sizes: '180x180' }],
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="id" data-scroll-behavior="smooth" className={`${plusJakartaSans.variable} ${ibmPlexMono.variable} ${cormorant.variable} ${outfit.variable}`}>
      <body className={plusJakartaSans.className}>
        <AppLayout>{children}</AppLayout>
        <Toaster
          position="bottom-right"
          richColors
          closeButton
          toastOptions={{
            style: {
              fontFamily: 'var(--font-plus-jakarta-sans)',
              fontSize: '14px',
            },
          }}
        />

      </body>
    </html>
  );
}