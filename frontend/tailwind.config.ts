import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        encre: "#0E2F2B",
        ardoise: "#476763",
        sauge: "#E8EEEA",
        papier: "#F7F5F0",
        miel: "#D98B2B",
        alerte: "#9B2C2C",
      },
      fontFamily: {
        titre: ["'Instrument Serif'", "Georgia", "serif"],
        texte: ["'Atkinson Hyperlegible'", "system-ui", "sans-serif"],
      },
      borderRadius: {
        douce: "1.25rem",
      },
      boxShadow: {
        carte: "0 1px 2px rgba(14, 47, 43, 0.06), 0 8px 24px -12px rgba(14, 47, 43, 0.25)",
      },
    },
  },
  plugins: [],
};

export default config;
