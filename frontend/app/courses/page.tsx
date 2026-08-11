"use client";

import { useCallback, useEffect, useState } from "react";
import { api, type Course } from "@/lib/api";

export default function Courses() {
  const [articles, setArticles] = useState<Course[]>([]);
  const [nom, setNom] = useState("");

  const charger = useCallback(async () => {
    setArticles(await api.get<Course[]>("/shopping"));
  }, []);

  useEffect(() => {
    void charger();
  }, [charger]);

  async function ajouter() {
    if (!nom.trim()) return;
    await api.post("/shopping", { name: nom.trim(), quantity: 1 });
    setNom("");
    await charger();
  }

  const categories = [...new Set(articles.map((a) => a.category))];

  return (
    <div className="flex flex-col gap-6">
      <h1 className="font-titre text-4xl">Liste de courses</h1>

      <div className="flex gap-3">
        <label htmlFor="article" className="sr-only">
          Nouvel article
        </label>
        <input
          id="article"
          value={nom}
          onChange={(e) => setNom(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && void ajouter()}
          placeholder="Ajouter un article"
          className="min-h-14 flex-1 rounded-douce border-2 border-sauge bg-white p-3 text-lg"
        />
        <button type="button" onClick={() => void ajouter()} className="min-h-14 rounded-douce bg-encre px-5 text-papier">
          Ajouter
        </button>
      </div>

      {articles.length === 0 && <p className="text-ardoise">La liste est vide.</p>}

      {categories.map((categorie) => (
        <section key={categorie} className="flex flex-col gap-2">
          <h2 className="text-sm uppercase tracking-wide text-ardoise">{categorie}</h2>
          <ul className="flex flex-col gap-2">
            {articles
              .filter((article) => article.category === categorie)
              .map((article) => (
                <li key={article.id} className="flex items-center gap-4 rounded-douce bg-white p-4 shadow-carte">
                  <input
                    type="checkbox"
                    checked={article.purchased}
                    onChange={async () => {
                      await api.patch(`/shopping/${article.id}?purchased=${!article.purchased}`);
                      await charger();
                    }}
                    className="h-7 w-7 accent-encre"
                    aria-label={`Marquer ${article.name} comme achete`}
                  />
                  <span className={`flex-1 ${article.purchased ? "line-through text-ardoise" : ""}`}>
                    {article.name}
                    {article.quantity > 1 ? ` (${article.quantity})` : ""}
                  </span>
                  <button
                    type="button"
                    onClick={async () => {
                      await api.delete(`/shopping/${article.id}`);
                      await charger();
                    }}
                    className="min-h-12 rounded-douce px-3 text-ardoise underline"
                  >
                    Retirer
                  </button>
                </li>
              ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
