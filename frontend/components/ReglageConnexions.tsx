"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";

type Connexion = {
  provider: string;
  connected: boolean;
  account: string | null;
  connected_since: string | null;
};

const NOMS: Record<string, string> = {
  google: "Google Agenda",
  microsoft: "Microsoft Outlook",
};

const DESCRIPTIONS: Record<string, string> = {
  google: "Pour qu'Alma voie tes rendez-vous Google et puisse en ajouter.",
  microsoft: "Pour tes rendez-vous Outlook, et l'envoi d'e-mails depuis ton adresse.",
};

export default function ReglageConnexions() {
  const [connexions, setConnexions] = useState<Connexion[]>([]);
  const [charge, setCharge] = useState(true);
  const [occupe, setOccupe] = useState<string | null>(null);
  const [message, setMessage] = useState<{ texte: string; erreur: boolean } | null>(null);

  const charger = useCallback(async () => {
    try {
      setConnexions(await api.get<Connexion[]>("/connexions"));
    } catch {
      setMessage({ texte: "Impossible d'afficher tes comptes pour le moment.", erreur: true });
    } finally {
      setCharge(false);
    }
  }, []);

  useEffect(() => {
    void charger();
  }, [charger]);

  // Au retour du service, l'adresse porte le resultat. On l'affiche puis on la nettoie pour
  // qu'un rafraichissement ne reaffiche pas un ancien message.
  useEffect(() => {
    const parametres = new URLSearchParams(window.location.search);
    const service = parametres.get("connexion");
    const resultat = parametres.get("resultat");
    if (!service || !resultat) return;

    const nom = NOMS[service] ?? service;
    setMessage(
      resultat === "succes"
        ? { texte: `${nom} est maintenant relie a Alma.`, erreur: false }
        : { texte: "Impossible de connecter ton compte. Tu peux reessayer.", erreur: true },
    );
    window.history.replaceState({}, "", window.location.pathname);
    void charger();
  }, [charger]);

  async function connecter(service: string) {
    setOccupe(service);
    setMessage(null);
    try {
      const { url } = await api.get<{ url: string }>(`/connexions/${service}/start`);
      window.location.href = url;
    } catch {
      setMessage({ texte: "Impossible de connecter ton compte. Tu peux reessayer.", erreur: true });
      setOccupe(null);
    }
  }

  async function deconnecter(service: string) {
    setOccupe(service);
    setMessage(null);
    try {
      await api.delete(`/connexions/${service}`);
      setMessage({ texte: `${NOMS[service] ?? service} a ete detache d'Alma.`, erreur: false });
      await charger();
    } catch {
      setMessage({ texte: "La deconnexion n'a pas abouti. Tu peux reessayer.", erreur: true });
    } finally {
      setOccupe(null);
    }
  }

  return (
    <section className="flex flex-col gap-3">
      <h2 className="font-titre text-2xl">Mes comptes</h2>
      <p className="text-sm text-ardoise">
        Relie ton agenda pour qu&apos;Alma connaisse tes rendez-vous. Tu peux le detacher quand tu
        veux.
      </p>

      {message && (
        <p
          aria-live="polite"
          className={`rounded-douce p-4 ${
            message.erreur ? "bg-alerte/10 text-alerte" : "bg-sauge"
          }`}
        >
          {message.texte}
        </p>
      )}

      {charge && <p className="text-ardoise">Verification en cours...</p>}

      <ul className="flex flex-col gap-2">
        {connexions.map((connexion) => (
          <li
            key={connexion.provider}
            className="flex flex-col gap-3 rounded-douce bg-white p-4 shadow-carte"
          >
            <div>
              <p className="text-lg">
                {NOMS[connexion.provider] ?? connexion.provider}{" "}
                {connexion.connected && (
                  <span className="text-base text-ardoise">· relie</span>
                )}
              </p>
              <p className="text-sm text-ardoise">
                {connexion.connected && connexion.account
                  ? connexion.account
                  : DESCRIPTIONS[connexion.provider] ?? ""}
              </p>
            </div>

            <button
              type="button"
              onClick={() =>
                void (connexion.connected
                  ? deconnecter(connexion.provider)
                  : connecter(connexion.provider))
              }
              disabled={occupe === connexion.provider}
              className={`min-h-14 rounded-douce px-4 text-lg disabled:opacity-50 ${
                connexion.connected ? "border-2 border-encre" : "bg-encre text-papier"
              }`}
            >
              {occupe === connexion.provider
                ? "Un instant..."
                : connexion.connected
                  ? "Detacher ce compte"
                  : "Relier ce compte"}
            </button>
          </li>
        ))}
      </ul>

      {!charge && connexions.length === 0 && (
        <p className="text-ardoise">
          Aucun service n&apos;est disponible. La personne qui a installe Alma peut en ajouter.
        </p>
      )}
    </section>
  );
}
