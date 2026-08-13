"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import ReglageConnexions from "@/components/ReglageConnexions";
import ReglageNotifications from "@/components/ReglageNotifications";
import { api, ApiError, type Profil, type Souvenir } from "@/lib/api";

type ConfigServeur = { llm_provider: string; push_enabled: boolean };

type Contact = {
  id: string;
  alias: string;
  full_name: string;
  phone: string | null;
  email: string | null;
  preferred_channel: string;
};

const NIVEAUX: { valeur: Profil["autonomy_level"]; titre: string; detail: string }[] = [
  {
    valeur: "prudent",
    titre: "Prudent",
    detail: "Alma demande ton accord des qu'elle modifie ou envoie quelque chose.",
  },
  {
    valeur: "equilibre",
    titre: "Equilibre",
    detail: "Alma agit seule sur tes listes et ton agenda, et demande pour les envois et suppressions.",
  },
  {
    valeur: "autonome",
    titre: "Autonome",
    detail: "Alma agit seule au maximum. Les envois et suppressions restent soumis a ton accord.",
  },
];

export default function Reglages() {
  const router = useRouter();
  const [profil, setProfil] = useState<Profil | null>(null);
  const [souvenirs, setSouvenirs] = useState<Souvenir[]>([]);
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [nouveau, setNouveau] = useState({ alias: "", full_name: "", phone: "", email: "" });
  const [erreur, setErreur] = useState<string | null>(null);
  const [config, setConfig] = useState<ConfigServeur | null>(null);

  const charger = useCallback(async () => {
    try {
      const [moi, memoire, repertoire, reglage] = await Promise.all([
        api.get<Profil>("/auth/me"),
        api.get<Souvenir[]>("/memories"),
        api.get<Contact[]>("/contacts"),
        api.get<ConfigServeur>("/config"),
      ]);
      setProfil(moi);
      setSouvenirs(memoire);
      setContacts(repertoire);
      setConfig(reglage);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) router.push("/connexion");
      else setErreur("Les reglages n'ont pas pu etre charges.");
    }
  }, [router]);

  useEffect(() => {
    void charger();
  }, [charger]);

  async function modifier(champs: Partial<Profil>) {
    const misAJour = await api.patch<Profil>("/auth/me", champs);
    setProfil(misAJour);
  }

  async function ajouterContact() {
    if (!nouveau.alias.trim() || !nouveau.full_name.trim()) return;
    try {
      await api.post("/contacts", {
        alias: nouveau.alias.trim(),
        full_name: nouveau.full_name.trim(),
        phone: nouveau.phone.trim() || null,
        email: nouveau.email.trim() || null,
      });
      setNouveau({ alias: "", full_name: "", phone: "", email: "" });
      await charger();
    } catch (e) {
      setErreur(e instanceof Error ? e.message : "Le contact n'a pas pu etre enregistre.");
    }
  }

  return (
    <div className="flex flex-col gap-10">
      <h1 className="font-titre text-4xl">Reglages</h1>

      {erreur && <p className="rounded-douce bg-alerte/10 p-4 text-alerte">{erreur}</p>}

      {config?.llm_provider === "mock" && (
        <p className="rounded-douce border-2 border-miel bg-white p-4 shadow-carte">
          Alma fonctionne en comprehension reduite. Elle ne reconnait que quelques tournures et
          repondra souvent qu&apos;elle n&apos;a pas compris.
          <span className="mt-1 block text-sm text-ardoise">
            Demande a la personne qui a installe Alma de terminer la configuration pour
            qu&apos;elle comprenne tout ce qu&apos;on lui dit.
          </span>
        </p>
      )}

      <section className="flex flex-col gap-3">
        <h2 className="font-titre text-2xl">Ce qu&apos;Alma peut faire seule</h2>
        {NIVEAUX.map((niveau) => (
          <button
            key={niveau.valeur}
            type="button"
            onClick={() => void modifier({ autonomy_level: niveau.valeur })}
            aria-pressed={profil?.autonomy_level === niveau.valeur}
            className={`rounded-douce border-2 p-4 text-left shadow-carte ${
              profil?.autonomy_level === niveau.valeur ? "border-encre bg-sauge" : "border-transparent bg-white"
            }`}
          >
            <span className="text-lg font-bold">{niveau.titre}</span>
            <span className="block text-sm text-ardoise">{niveau.detail}</span>
          </button>
        ))}
        <p className="text-sm text-ardoise">
          Quel que soit le niveau, un envoi de message, un e-mail ou une suppression demande toujours ton accord.
        </p>
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="font-titre text-2xl">Ma voix</h2>
        <label className="flex min-h-16 items-center justify-between gap-4 rounded-douce bg-white p-4 shadow-carte">
          <span>
            Lire les reponses a voix haute
            <span className="block text-sm text-ardoise">La voix reste sur ton appareil.</span>
          </span>
          <input
            type="checkbox"
            checked={profil?.voice_replies ?? false}
            onChange={(e) => void modifier({ voice_replies: e.target.checked })}
            className="h-7 w-7 accent-encre"
          />
        </label>
        <label className="flex min-h-16 items-center justify-between gap-4 rounded-douce bg-white p-4 shadow-carte">
          <span>
            Autoriser Alma a retenir des choses
            <span className="block text-sm text-ardoise">Desactive: elle oublie tout d&apos;une fois a l&apos;autre.</span>
          </span>
          <input
            type="checkbox"
            checked={profil?.memory_enabled ?? false}
            onChange={(e) => void modifier({ memory_enabled: e.target.checked })}
            className="h-7 w-7 accent-encre"
          />
        </label>
      </section>

      <ReglageConnexions />

      <ReglageNotifications />

      <section className="flex flex-col gap-3">
        <h2 className="font-titre text-2xl">Ce qu&apos;Alma sait de moi</h2>
        {souvenirs.length === 0 && <p className="text-ardoise">Rien pour l&apos;instant.</p>}
        <ul className="flex flex-col gap-2">
          {souvenirs.map((souvenir) => (
            <li key={souvenir.id} className="flex items-center gap-3 rounded-douce bg-white p-4 shadow-carte">
              <span className="flex-1">
                {souvenir.value}
                <span className="block text-sm text-ardoise">{souvenir.key}</span>
              </span>
              <button
                type="button"
                onClick={async () => {
                  await api.delete(`/memories/${souvenir.id}`);
                  await charger();
                }}
                className="min-h-12 rounded-douce px-3 underline"
              >
                Oublier
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="font-titre text-2xl">Mes contacts</h2>
        <p className="text-sm text-ardoise">
          Alma n&apos;invente jamais un numero: elle n&apos;ecrit qu&apos;aux personnes enregistrees ici.
        </p>
        <ul className="flex flex-col gap-2">
          {contacts.map((contact) => (
            <li key={contact.id} className="flex items-center gap-3 rounded-douce bg-white p-4 shadow-carte">
              <span className="flex-1">
                {contact.alias}
                <span className="block text-sm text-ardoise">
                  {contact.full_name} {contact.phone ?? contact.email ?? ""}
                </span>
              </span>
              <button
                type="button"
                onClick={async () => {
                  await api.delete(`/contacts/${contact.id}`);
                  await charger();
                }}
                className="min-h-12 rounded-douce px-3 underline"
              >
                Retirer
              </button>
            </li>
          ))}
        </ul>

        <div className="flex flex-col gap-2 rounded-douce bg-white p-4 shadow-carte">
          <label className="flex flex-col gap-1 text-sm">
            Surnom (celui que tu dis a voix haute)
            <input
              value={nouveau.alias}
              onChange={(e) => setNouveau({ ...nouveau, alias: e.target.value })}
              className="min-h-14 rounded-douce border-2 border-sauge p-3 text-lg"
            />
          </label>
          <label className="flex flex-col gap-1 text-sm">
            Nom complet
            <input
              value={nouveau.full_name}
              onChange={(e) => setNouveau({ ...nouveau, full_name: e.target.value })}
              className="min-h-14 rounded-douce border-2 border-sauge p-3 text-lg"
            />
          </label>
          <label className="flex flex-col gap-1 text-sm">
            Telephone (format +33...)
            <input
              value={nouveau.phone}
              onChange={(e) => setNouveau({ ...nouveau, phone: e.target.value })}
              className="min-h-14 rounded-douce border-2 border-sauge p-3 text-lg"
            />
          </label>
          <label className="flex flex-col gap-1 text-sm">
            Adresse e-mail
            <input
              type="email"
              value={nouveau.email}
              onChange={(e) => setNouveau({ ...nouveau, email: e.target.value })}
              className="min-h-14 rounded-douce border-2 border-sauge p-3 text-lg"
            />
          </label>
          <button
            type="button"
            onClick={() => void ajouterContact()}
            className="min-h-14 rounded-douce bg-encre text-papier"
          >
            Enregistrer le contact
          </button>
        </div>
      </section>

      <button
        type="button"
        onClick={async () => {
          await api.post("/auth/logout");
          router.push("/connexion");
        }}
        className="min-h-16 rounded-douce border-2 border-encre text-lg"
      >
        Se deconnecter
      </button>
    </div>
  );
}
