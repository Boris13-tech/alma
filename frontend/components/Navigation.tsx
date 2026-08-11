"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const ONGLETS = [
  { href: "/", libelle: "Aujourd'hui", icone: "☀" },
  { href: "/chat", libelle: "Parler", icone: "✎" },
  { href: "/taches", libelle: "Taches", icone: "✓" },
  { href: "/courses", libelle: "Courses", icone: "🧺" },
  { href: "/agenda", libelle: "Agenda", icone: "▦" },
  { href: "/reglages", libelle: "Reglages", icone: "⚙" },
];

export default function Navigation() {
  const chemin = usePathname();
  if (chemin === "/connexion") return null;
  return (
    <nav
      aria-label="Navigation principale"
      className="sticky bottom-0 z-10 border-t border-sauge bg-papier/95 backdrop-blur"
    >
      <ul className="mx-auto flex max-w-xl justify-between px-2 py-1">
        {ONGLETS.map((onglet) => {
          const actif = chemin === onglet.href;
          return (
            <li key={onglet.href} className="flex-1">
              <Link
                href={onglet.href}
                aria-current={actif ? "page" : undefined}
                className={`flex min-h-16 flex-col items-center justify-center gap-1 rounded-douce px-1 py-2 text-xs
                  ${actif ? "bg-sauge font-bold text-encre" : "text-ardoise"}`}
              >
                <span aria-hidden className="text-lg">{onglet.icone}</span>
                {onglet.libelle}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
