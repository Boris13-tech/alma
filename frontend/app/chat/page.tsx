"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import BoutonParler from "@/components/BoutonParler";
import CarteConfirmation from "@/components/CarteConfirmation";
import TranscriptionEnCours from "@/components/TranscriptionEnCours";
import { api, ApiError, type Profil } from "@/lib/api";
import { useConversation } from "@/lib/useConversation";

export default function Conversation() {
  const router = useRouter();
  const [texte, setTexte] = useState("");
  const [profil, setProfil] = useState<Profil | null>(null);
  const bas = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api
      .get<Profil>("/auth/me")
      .then(setProfil)
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) router.push("/connexion");
      });
  }, [router]);

  const conversation = useConversation({ lectureAuto: profil?.voice_replies ?? true });

  useEffect(() => {
    bas.current?.scrollIntoView({ behavior: "smooth" });
  }, [conversation.bulles, conversation.attente, conversation.provisoire]);

  return (
    <div className="flex min-h-[70dvh] flex-col gap-5">
      <h1 className="font-titre text-4xl">Parler avec Alma</h1>

      <div className="flex flex-1 flex-col gap-3">
        {conversation.bulles.length === 0 && (
          <p className="rounded-douce bg-white p-5 text-ardoise shadow-carte">
            Par exemple: « Rappelle-moi d&apos;appeler maman demain a 18h ».
          </p>
        )}
        {conversation.bulles.map((bulle, index) => (
          <p
            key={index}
            aria-live={bulle.role === "assistant" ? "polite" : undefined}
            className={`max-w-[85%] rounded-douce p-4 text-lg shadow-carte ${
              bulle.role === "user" ? "self-end bg-sauge" : "self-start bg-white"
            }`}
          >
            {bulle.content}
          </p>
        ))}

        <TranscriptionEnCours etat={conversation.etat} texte={conversation.provisoire} />

        {conversation.attente.map((action) => (
          <CarteConfirmation
            key={action.id}
            action={action}
            onResolu={(message) => conversation.retirerAttente(action.id, message)}
          />
        ))}
        <div ref={bas} />
      </div>

      {conversation.erreur && (
        <p className="rounded-douce bg-alerte/10 p-4 text-alerte">{conversation.erreur}</p>
      )}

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
              void conversation.envoyer(texte);
              setTexte("");
            }
          }}
          placeholder="Ecris ici"
          className="flex-1 rounded-douce border-2 border-sauge bg-white p-4 text-lg"
        />
        <div className="flex flex-col items-center gap-2">
          <BoutonParler
            etat={conversation.etat}
            disponible={conversation.disponible}
            mainsLibres={conversation.mainsLibres}
            onAppui={conversation.basculerEcoute}
          onInterrompre={conversation.interrompre}
            onMainsLibres={conversation.basculerMainsLibres}
            taille="petit"
          />
          <button
            type="button"
            onClick={() => {
              void conversation.envoyer(texte);
              setTexte("");
            }}
            disabled={conversation.etat === "reflexion" || !texte.trim()}
            className="min-h-14 rounded-douce bg-encre px-5 text-papier disabled:opacity-40"
          >
            Envoyer
          </button>
        </div>
      </div>
    </div>
  );
}
