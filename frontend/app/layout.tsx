import type { Metadata, Viewport } from "next";
import EnregistrementServiceWorker from "@/components/EnregistrementServiceWorker";
import Navigation from "@/components/Navigation";
import "./globals.css";

export const metadata: Metadata = {
  title: "Alma",
  description: "Assistante personnelle: agenda, taches, courses, rappels.",
  manifest: "/manifest.webmanifest",
  applicationName: "Alma",
  appleWebApp: { capable: true, title: "Alma", statusBarStyle: "default" },
  icons: {
    icon: [
      { url: "/icone-192.png", sizes: "192x192", type: "image/png" },
      { url: "/icone-512.png", sizes: "512x512", type: "image/png" },
    ],
    apple: "/apple-touch-icon.png",
  },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#0E2F2B",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="fr">
      <head>
        {/* Polices chargees par le navigateur: la compilation reste possible hors ligne. */}
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="" />
        <link
          href="https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible:wght@400;700&family=Instrument+Serif&display=swap"
          rel="stylesheet"
        />
      </head>
      <body>
        <div className="mx-auto flex min-h-dvh max-w-xl flex-col">
          <main className="flex-1 px-5 pb-6 pt-8">{children}</main>
          <Navigation />
        </div>
        <EnregistrementServiceWorker />
      </body>
    </html>
  );
}
