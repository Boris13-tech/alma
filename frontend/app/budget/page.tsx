"use client";

import { useEffect, useState } from "react";
import { api, jourEtHeure, type Depense } from "@/lib/api";

type Resume = { total: number; breakdown: Record<string, number>; days: number };

export default function Budget() {
  const [depenses, setDepenses] = useState<Depense[]>([]);
  const [resume, setResume] = useState<Resume | null>(null);

  useEffect(() => {
    void (async () => {
      setDepenses(await api.get<Depense[]>("/expenses?days=30"));
      setResume(await api.get<Resume>("/expenses/summary?days=30"));
    })();
  }, []);

  return (
    <div className="flex flex-col gap-6">
      <h1 className="font-titre text-4xl">Tes depenses</h1>

      {resume && (
        <div className="rounded-douce bg-white p-5 shadow-carte">
          <p className="text-3xl font-bold">{resume.total.toFixed(2)} €</p>
          <p className="text-ardoise">sur les {resume.days} derniers jours</p>
          <ul className="mt-4 flex flex-col gap-1">
            {Object.entries(resume.breakdown).map(([categorie, montant]) => (
              <li key={categorie} className="flex justify-between">
                <span>{categorie}</span>
                <span className="tabular-nums">{montant.toFixed(2)} €</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <ul className="flex flex-col gap-2">
        {depenses.map((depense) => (
          <li key={depense.id} className="flex justify-between rounded-douce bg-white p-4 shadow-carte">
            <span>
              {depense.label ?? depense.category}
              <span className="block text-sm text-ardoise">{jourEtHeure(depense.occurred_at)}</span>
            </span>
            <span className="tabular-nums">{depense.amount.toFixed(2)} €</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
