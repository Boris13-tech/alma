"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";

export default function Connexion() {
  const router = useRouter();
  const [mode, setMode] = useState<"connexion" | "creation">("connexion");
  const [email, setEmail] = useState("");
  const [motDePasse, setMotDePasse] = useState("");
  const [prenom, setPrenom] = useState("");
  const [erreur, setErreur] = useState<string | null>(null);
  const [enCours, setEnCours] = useState(false);

  async function valider() {
    setEnCours(true);
    setErreur(null);
    try {
      if (mode === "creation") {
        await api.post("/auth/register", {
          email,
          password: motDePasse,
          display_name: prenom || "Bonjour",
          timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        });
      } else {
        await api.post("/auth/login", { email, password: motDePasse });
      }
      router.push("/");
    } catch (e) {
      setErreur(e instanceof Error ? e.message : "La connexion a echoue.");
    } finally {
      setEnCours(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <h1 className="font-titre text-4xl">
        {mode === "connexion" ? "Content de te revoir" : "Creer ton espace"}
      </h1>

      {mode === "creation" && (
        <label className="flex flex-col gap-2 text-lg">
          Ton prenom
          <input
            value={prenom}
            onChange={(e) => setPrenom(e.target.value)}
            className="min-h-14 rounded-douce border-2 border-sauge bg-white p-3"
            autoComplete="given-name"
          />
        </label>
      )}

      <label className="flex flex-col gap-2 text-lg">
        Adresse e-mail
        <input
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          className="min-h-14 rounded-douce border-2 border-sauge bg-white p-3"
          autoComplete="email"
        />
      </label>

      <label className="flex flex-col gap-2 text-lg">
        Mot de passe
        <input
          type="password"
          value={motDePasse}
          onChange={(e) => setMotDePasse(e.target.value)}
          className="min-h-14 rounded-douce border-2 border-sauge bg-white p-3"
          autoComplete={mode === "creation" ? "new-password" : "current-password"}
        />
        {mode === "creation" && <span className="text-sm text-ardoise">Au moins 10 caracteres.</span>}
      </label>

      {erreur && <p className="rounded-douce bg-alerte/10 p-4 text-alerte">{erreur}</p>}

      <button
        type="button"
        onClick={() => void valider()}
        disabled={enCours}
        className="min-h-16 rounded-douce bg-encre text-lg text-papier disabled:opacity-50"
      >
        {mode === "connexion" ? "Se connecter" : "Creer mon espace"}
      </button>

      <button
        type="button"
        onClick={() => setMode(mode === "connexion" ? "creation" : "connexion")}
        className="text-base underline underline-offset-4"
      >
        {mode === "connexion" ? "Je n'ai pas encore de compte" : "J'ai deja un compte"}
      </button>
    </div>
  );
}
