"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import BoutonParler from "@/components/BoutonParler";
import CarteConfirmation from "@/components/CarteConfirmation";
import { api, ApiError, heure, type ActionEnAttente, type PlanDuJour, type Profil, type ReponseAgent } from "@/lib/api";
import { lire } from "@/lib/voix";

type Ligne = { heure: string; texte: string; genre: string };

function assembler(plan: PlanDuJour): Ligne[] {
  const lignes: Ligne[] = [
    ...plan.events.map((e) => ({ heure: heure(e.start_at), texte: e.title, genre: "Rendez-vous" })),
    ...plan.reminders.map((r) => ({ heure: heure(r.trigger_at), texte: r.message, genre: "Rappel" })),
    ...plan.tasks.map((t) => ({ heure: heure(t.due_at), texte: t.title, genre: "Tache" })),
    ...plan.study_sessions.map((s) => ({ heure: heure(s.start_at), texte: s.topic, genre: "Revision" })),
  ];
  return lignes.sort((a, b) => a.heure.localeCompare(b.heure));
}

export default function Accueil() {
  const router = useRouter();
  const [profil, setProfil] = useState<Profil | null>(null);
  const [plan, setPlan] = useState<PlanDuJour | null>(null);
  const [reponse, setReponse] = useState<string>("");
  const [attente, setAttente] = useState<ActionEnAttente[]>([]);
  const [erreur, setErreur] = useState<string | null>(null);

  const charger = useCallback(async () => {
    try {
      const [moi, journee] = await Promise.all([
        api.get<Profil>("/auth/me"),
        api.get<PlanDuJour>("/plan/today"),
      ]);
      setProfil(moi);
      setPlan(journee);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) router.push("/connexion");
      else setErreur("Impossible de charger la journee. Verifie ta connexion.");
    }
  }, [router]);

  useEffect(() => {
    void charger();
  }, [charger]);

  async function envoyer(texte: string) {
    setErreur(null);
    try {
      const resultat = await api.post<ReponseAgent>("/chat/message", { message: texte });
      setReponse(resultat.reply);
      setAttente(resultat.pending);
      if (profil?.voice_replies && resultat.reply) lire(resultat.reply);
      await charger();
    } catch {
      setErreur("Je n'ai pas pu joindre l'assistante. Reessaie dans un instant.");
    }
  }

  const lignes = plan ? assembler(plan) : [];

  return (
    <div className="flex flex-col gap-8">
      <header>
        <p className="text-ardoise">
          {new Date().toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" })}
        </p>
        <h1 className="font-titre text-5xl leading-tight">
          Bonjour{profil ? ` ${profil.display_name}` : ""}.
        </h1>
        <p className="mt-2 text-lg text-ardoise">Dis-moi ce dont tu as besoin.</p>
      </header>

      <div className="flex flex-col items-center gap-4">
        <BoutonParler onTexte={envoyer} />
        <a href="/chat" className="text-base underline underline-offset-4">
          ou ecrire un message
        </a>
      </div>

      {erreur && <p className="rounded-douce bg-alerte/10 p-4 text-alerte">{erreur}</p>}

      {reponse && (
        <p className="rounded-douce bg-white p-5 text-lg shadow-carte" aria-live="polite">
          {reponse}
        </p>
      )}

      {attente.map((action) => (
        <CarteConfirmation
          key={action.id}
          action={action}
          onResolu={(message) => {
            setReponse(message);
            setAttente((liste) => liste.filter((a) => a.id !== action.id));
            void charger();
          }}
        />
      ))}

      <section aria-labelledby="titre-journee" className="flex flex-col gap-3">
        <h2 id="titre-journee" className="font-titre text-3xl">
          Aujourd&apos;hui
        </h2>
        {lignes.length === 0 && (
          <p className="rounded-douce bg-white p-5 text-ardoise shadow-carte">
            Rien de prevu. Demande-moi d&apos;ajouter un rappel ou un rendez-vous.
          </p>
        )}
        <ul className="flex flex-col gap-3">
          {lignes.map((ligne, index) => (
            <li key={`${ligne.texte}-${index}`} className="flex gap-4 rounded-douce bg-white p-4 shadow-carte">
              <span className="w-16 shrink-0 font-bold tabular-nums">{ligne.heure || "--:--"}</span>
              <span className="flex-1">
                {ligne.texte}
                <span className="block text-sm text-ardoise">{ligne.genre}</span>
              </span>
            </li>
          ))}
        </ul>
        {plan && plan.shopping_pending > 0 && (
          <a href="/courses" className="rounded-douce bg-sauge p-4 text-lg">
            {plan.shopping_pending} article(s) sur ta liste de courses
          </a>
        )}
      </section>
    </div>
  );
}
