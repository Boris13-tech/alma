"use client";

import { useCallback, useEffect, useState } from "react";
import { api, jourEtHeure, type Tache } from "@/lib/api";

export default function Taches() {
  const [taches, setTaches] = useState<Tache[]>([]);
  const [titre, setTitre] = useState("");
  const [erreur, setErreur] = useState<string | null>(null);

  const charger = useCallback(async () => {
    try {
      setTaches(await api.get<Tache[]>("/tasks"));
    } catch {
      setErreur("La liste des taches n'a pas pu etre chargee.");
    }
  }, []);

  useEffect(() => {
    void charger();
  }, [charger]);

  async function ajouter() {
    if (!titre.trim()) return;
    await api.post("/tasks", { title: titre.trim() });
    setTitre("");
    await charger();
  }

  async function basculer(tache: Tache) {
    await api.patch(`/tasks/${tache.id}`, { status: tache.status === "faite" ? "a_faire" : "faite" });
    await charger();
  }

  return (
    <div className="flex flex-col gap-6">
      <h1 className="font-titre text-4xl">Tes taches</h1>

      <div className="flex gap-3">
        <label htmlFor="tache" className="sr-only">
          Nouvelle tache
        </label>
        <input
          id="tache"
          value={titre}
          onChange={(e) => setTitre(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && void ajouter()}
          placeholder="Ajouter une tache"
          className="min-h-14 flex-1 rounded-douce border-2 border-sauge bg-white p-3 text-lg"
        />
        <button type="button" onClick={() => void ajouter()} className="min-h-14 rounded-douce bg-encre px-5 text-papier">
          Ajouter
        </button>
      </div>

      {erreur && <p className="rounded-douce bg-alerte/10 p-4 text-alerte">{erreur}</p>}

      <ul className="flex flex-col gap-3">
        {taches.length === 0 && <li className="text-ardoise">Aucune tache pour le moment.</li>}
        {taches.map((tache) => (
          <li key={tache.id} className="flex items-center gap-4 rounded-douce bg-white p-4 shadow-carte">
            <input
              type="checkbox"
              checked={tache.status === "faite"}
              onChange={() => void basculer(tache)}
              className="h-7 w-7 accent-encre"
              aria-label={`Marquer ${tache.title} comme faite`}
            />
            <span className="flex-1">
              <span className={tache.status === "faite" ? "line-through text-ardoise" : ""}>{tache.title}</span>
              <span className="block text-sm text-ardoise">{jourEtHeure(tache.due_at)}</span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
