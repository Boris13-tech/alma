"use client";

import { useCallback, useEffect, useState } from "react";
import { api, jourEtHeure, type Evenement } from "@/lib/api";

export default function Agenda() {
  const [evenements, setEvenements] = useState<Evenement[]>([]);
  const [erreur, setErreur] = useState<string | null>(null);

  const charger = useCallback(async () => {
    try {
      setEvenements(await api.get<Evenement[]>("/calendar/events?days=14"));
      setErreur(null);
    } catch (e) {
      setErreur(e instanceof Error ? e.message : "Le calendrier n'a pas repondu.");
    }
  }, []);

  useEffect(() => {
    void charger();
  }, [charger]);

  return (
    <div className="flex flex-col gap-6">
      <h1 className="font-titre text-4xl">Ton agenda</h1>
      <p className="text-ardoise">Les quinze prochains jours.</p>

      {erreur && <p className="rounded-douce bg-alerte/10 p-4 text-alerte">{erreur}</p>}

      <ul className="flex flex-col gap-3">
        {evenements.length === 0 && !erreur && <li className="text-ardoise">Aucun rendez-vous prevu.</li>}
        {evenements.map((evenement) => (
          <li key={evenement.id} className="rounded-douce bg-white p-4 shadow-carte">
            <p className="text-lg">{evenement.title}</p>
            <p className="text-sm text-ardoise">{jourEtHeure(evenement.start_at)}</p>
            {evenement.location && <p className="text-sm text-ardoise">{evenement.location}</p>}
          </li>
        ))}
      </ul>
    </div>
  );
}
