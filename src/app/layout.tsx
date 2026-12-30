import React from 'react';
import type { Metadata, Viewport } from 'next';
import { IBM_Plex_Mono, Cormorant_Garamond, Outfit } from 'next/font/google';
import '../styles/tailwind.css';
import '../styles/index.css';
import '../styles/zafeb-data-tables.css';
import '../styles/zafeb-dropdowns.css';
import '../styles/zafeb-typography.css';
import { salesFont } from '@/app/transactions/sales/components/salesFont';
import { Toaster } from 'sonner';
import AppLayout from '@/components/AppLayout';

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
  // Google Translate mengganti potongan teks halaman, sehingga angka dan nama perusahaan yang berubah sesudahnya tetap menampilkan nilai lama.
  other: { google: 'notranslate' },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" translate="no" data-scroll-behavior="smooth" className={`${salesFont.variable} ${ibmPlexMono.variable} ${cormorant.variable} ${outfit.variable}`}>
      <body className={`${salesFont.className} zafeb-ui`}>
        <AppLayout>{children}</AppLayout>
        <Toaster
          position="bottom-right"
          richColors
          closeButton
          toastOptions={{
            style: {
              fontFamily: 'var(--font-sans)',
              fontSize: '13px',
            },
          }}
        />

      </body>
    </html>
  );
}