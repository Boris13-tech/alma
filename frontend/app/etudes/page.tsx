"use client";

import { useEffect, useState } from "react";
import { api, jourEtHeure, type Revision } from "@/lib/api";

export default function Etudes() {
  const [sessions, setSessions] = useState<Revision[]>([]);

  useEffect(() => {
    void api.get<Revision[]>("/study/sessions?days=21").then(setSessions);
  }, []);

  const minutes = sessions.reduce(
    (total, session) =>
      total + (new Date(session.end_at).getTime() - new Date(session.start_at).getTime()) / 60000,
    0,
  );

  return (
    <div className="flex flex-col gap-6">
      <h1 className="font-titre text-4xl">Tes revisions</h1>
      <p className="rounded-douce bg-sauge p-4 text-lg">
        {Math.round(minutes / 60)} heures planifiees sur les trois prochaines semaines.
      </p>
      <ul className="flex flex-col gap-2">
        {sessions.length === 0 && (
          <li className="text-ardoise">
            Demande a Alma: « J&apos;ai un examen vendredi, organise mes revisions ».
          </li>
        )}
        {sessions.map((session) => (
          <li key={session.id} className="rounded-douce bg-white p-4 shadow-carte">
            <p>{session.topic}</p>
            <p className="text-sm text-ardoise">{jourEtHeure(session.start_at)}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}
