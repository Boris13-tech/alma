"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, type ActionEnAttente, type ReponseAgent } from "@/lib/api";
import { MoteurDictee, dicteeDisponible, lire, prechargerVoix, stopperLecture } from "@/lib/voix";

export type EtatVocal =
  | "repos" // prete, rien en cours
  | "ecoute"
  | "reflexion"
  | "parole"
  | "attente_confirmation" // une action sensible attend un accord explicite
  | "erreur";
export type Bulle = { role: "user" | "assistant"; content: string };

type Options = {
  /** Lire les reponses a voix haute (reglage du profil). */
  lectureAuto: boolean;
  /** Appele apres chaque tour reussi, pour rafraichir les ecrans de donnees. */
  apresTour?: () => void | Promise<void>;
};

/**
 * Boucle de conversation vocale.
 *
 * Le point important est le mode mains libres: la personne appuie une fois, parle, Alma repond
 * a voix haute, puis l'ecoute repart toute seule. Elle n'a plus a viser un bouton entre chaque
 * phrase, ce qui est exactement ce qui rendait la version precedente penible.
 *
 * Le micro est coupe pendant que la synthese parle. Sans cela, Alma s'entend elle-meme et se
 * repond en boucle: les navigateurs n'offrent pas d'annulation d'echo fiable sur cette API.
 */
export function useConversation({ lectureAuto, apresTour }: Options) {
  const [etat, setEtat] = useState<EtatVocal>("repos");
  const [bulles, setBulles] = useState<Bulle[]>([]);
  const [provisoire, setProvisoire] = useState("");
  const [attente, setAttente] = useState<ActionEnAttente[]>([]);
  const [erreur, setErreur] = useState<string | null>(null);
  const [mainsLibres, setMainsLibres] = useState(false);
  const [disponible, setDisponible] = useState(true);

  const moteur = useRef<MoteurDictee | null>(null);
  const conversation = useRef<string | null>(null);
  const mainsLibresRef = useRef(false);
  const lectureAutoRef = useRef(lectureAuto);
  const occupe = useRef(false);

  useEffect(() => {
    lectureAutoRef.current = lectureAuto;
  }, [lectureAuto]);

  useEffect(() => {
    mainsLibresRef.current = mainsLibres;
  }, [mainsLibres]);

  const envoyer = useCallback(
    async (texte: string) => {
      const propre = texte.trim();
      if (!propre || occupe.current) return;
      occupe.current = true;
      setProvisoire("");
      setErreur(null);
      setBulles((liste) => [...liste, { role: "user", content: propre }]);
      setEtat("reflexion");

      // Micro coupe pendant la reflexion et la reponse: Alma ne doit pas s'entendre parler.
      const reprendreEcoute = mainsLibresRef.current;
      moteur.current?.arreter();

      try {
        const resultat = await api.post<ReponseAgent>("/chat/message", {
          message: propre,
          conversation_id: conversation.current,
        });
        conversation.current = resultat.conversation_id;
        setBulles((liste) => [...liste, { role: "assistant", content: resultat.reply }]);
        setAttente(resultat.pending);
        await apresTour?.();

        if (lectureAutoRef.current && resultat.reply) {
          setEtat("parole");
          await lire(resultat.reply);
        }

        // Une action attend un accord: on rend la main plutot que de relancer le micro,
        // parce qu'un « oui » dicte ne doit jamais valider un envoi a la place d'un appui.
        if (resultat.pending.length > 0) {
          // Une action sensible attend un accord: la boucle s'arrete et l'etat le montre.
          setMainsLibres(false);
          setEtat("attente_confirmation");
        } else if (reprendreEcoute) {
          moteur.current?.demarrer();
          setEtat("ecoute");
        } else {
          setEtat("repos");
        }
      } catch {
        setErreur("Je n'ai pas pu joindre Alma. Verifie ta connexion et reessaie.");
        setEtat("erreur");
      } finally {
        occupe.current = false;
      }
    },
    [apresTour],
  );

  useEffect(() => {
    setDisponible(dicteeDisponible());
    prechargerVoix();
    moteur.current = new MoteurDictee({
      onProvisoire: setProvisoire,
      onPhrase: (phrase) => void envoyer(phrase),
      onDemarrage: () => setEtat((actuel) => (actuel === "reflexion" ? actuel : "ecoute")),
      onParoleDetectee: stopperLecture,
      onErreur: (message) => {
        setErreur(message);
        setEtat("erreur");
        setMainsLibres(false);
      },
      onArret: () => setEtat((actuel) => (actuel === "ecoute" ? "repos" : actuel)),
    });
    return () => {
      moteur.current?.arreter();
      stopperLecture();
    };
  }, [envoyer]);

  const demarrerEcoute = useCallback(() => {
    stopperLecture();
    setErreur(null);
    if (moteur.current?.demarrer()) setEtat("ecoute");
  }, []);

  const arreterEcoute = useCallback(() => {
    moteur.current?.arreter();
    setProvisoire("");
    setEtat("repos");
    setMainsLibres(false);
  }, []);

  const basculerEcoute = useCallback(() => {
    if (etat === "ecoute") arreterEcoute();
    else demarrerEcoute();
  }, [etat, arreterEcoute, demarrerEcoute]);

  const basculerMainsLibres = useCallback(() => {
    setMainsLibres((actuel) => {
      const suivant = !actuel;
      if (suivant && etat !== "ecoute") demarrerEcoute();
      return suivant;
    });
  }, [etat, demarrerEcoute]);

  const retirerAttente = useCallback(
    (id: string, message: string) => {
      setBulles((liste) => [...liste, { role: "assistant", content: message }]);
      setAttente((liste) => {
        const restantes = liste.filter((action) => action.id !== id);
        setEtat(restantes.length > 0 ? "attente_confirmation" : "repos");
        return restantes;
      });
      if (lectureAutoRef.current && message) void lire(message);
    },
    [],
  );

  /** Coupe la parole d'Alma. La personne doit pouvoir l'interrompre a tout moment. */
  const interrompre = useCallback(() => {
    stopperLecture();
    setEtat((actuel) => (actuel === "parole" ? "repos" : actuel));
  }, []);

  return {
    etat,
    bulles,
    provisoire,
    attente,
    erreur,
    disponible,
    mainsLibres,
    envoyer,
    basculerEcoute,
    arreterEcoute,
    basculerMainsLibres,
    retirerAttente,
    interrompre,
  };
}
