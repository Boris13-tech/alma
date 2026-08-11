"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import BoutonParler from "@/components/BoutonParler";
import CarteConfirmation from "@/components/CarteConfirmation";
import { api, ApiError, type ActionEnAttente, type Profil, type ReponseAgent } from "@/lib/api";
import { lire, stopperLecture } from "@/lib/voix";

type Bulle = { role: "user" | "assistant"; content: string };

export default function Conversation() {
  const router = useRouter();
  const [bulles, setBulles] = useState<Bulle[]>([]);
  const [texte, setTexte] = useState("");
  const [conversation, setConversation] = useState<string | null>(null);
  const [attente, setAttente] = useState<ActionEnAttente[]>([]);
  const [enCours, setEnCours] = useState(false);
  const [profil, setProfil] = useState<Profil | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const bas = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api
      .get<Profil>("/auth/me")
      .then(setProfil)
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) router.push("/connexion");
      });
    return () => stopperLecture();
  }, [router]);

  useEffect(() => {
    bas.current?.scrollIntoView({ behavior: "smooth" });
  }, [bulles, attente]);

  async function envoyer(message: string) {
    const propre = message.trim();
    if (!propre || enCours) return;
    setTexte("");
    setErreur(null);
    setBulles((liste) => [...liste, { role: "user", content: propre }]);
    setEnCours(true);
    try {
      const resultat = await api.post<ReponseAgent>("/chat/message", {
        message: propre,
        conversation_id: conversation,
      });
      setConversation(resultat.conversation_id);
      setBulles((liste) => [...liste, { role: "assistant", content: resultat.reply }]);
      setAttente(resultat.pending);
      if (profil?.voice_replies && resultat.reply) lire(resultat.reply);
    } catch {
      setErreur("Le message n'est pas parti. Verifie ta connexion et reessaie.");
    } finally {
      setEnCours(false);
    }
  }

  return (
    <div className="flex min-h-[70dvh] flex-col gap-5">
      <h1 className="font-titre text-4xl">Parler avec Alma</h1>

      <div className="flex flex-1 flex-col gap-3" aria-live="polite">
        {bulles.length === 0 && (
          <p className="rounded-douce bg-white p-5 text-ardoise shadow-carte">
            Par exemple: « Rappelle-moi d&apos;appeler maman demain a 18h ».
          </p>
        )}
        {bulles.map((bulle, index) => (
          <p
            key={index}
            className={`max-w-[85%] rounded-douce p-4 text-lg shadow-carte ${
              bulle.role === "user" ? "self-end bg-sauge" : "self-start bg-white"
            }`}
          >
            {bulle.content}
          </p>
        ))}
        {attente.map((action) => (
          <CarteConfirmation
            key={action.id}
            action={action}
            onResolu={(message) => {
              setBulles((liste) => [...liste, { role: "assistant", content: message }]);
              setAttente((liste) => liste.filter((a) => a.id !== action.id));
            }}
          />
        ))}
        <div ref={bas} />
      </div>

      {erreur && <p className="rounded-douce bg-alerte/10 p-4 text-alerte">{erreur}</p>}

      <div className="sticky bottom-0 flex items-end gap-3 bg-papier pb-2 pt-3">
        <label htmlFor="message" className="sr-only">
          Ton message
        </label>
        <textarea
          id="message"
          value={texte}
          rows={2}
          onChange={(event) => setTexte(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              void envoyer(texte);
            }
          }}
          placeholder="Ecris ici"
          className="flex-1 rounded-douce border-2 border-sauge bg-white p-4 text-lg"
        />
        <div className="flex flex-col items-center gap-2">
          <BoutonParler onTexte={envoyer} taille="petit" label="Dicter" />
          <button
            type="button"
            onClick={() => void envoyer(texte)}
            disabled={enCours || !texte.trim()}
            className="min-h-14 rounded-douce bg-encre px-5 text-papier disabled:opacity-40"
          >
            Envoyer
          </button>
        </div>
      </div>
    </div>
  );
}
