"use client";

/**
 * Moteur vocal: reconnaissance et synthese via l'API Web Speech du navigateur.
 * Rien ne sort de l'appareil, aucun service tiers, aucune cle.
 *
 * Ce que ce module resout, et que la version naive ne resolvait pas:
 *  - la dictee s'arretait apres une seule phrase (continuous a false, aucun redemarrage);
 *  - le moteur du navigateur coupe la session tout seul au bout de quelques secondes de silence,
 *    ce qui est indistinguable d'un arret volontaire si on ne suit pas l'intention;
 *  - la synthese de Chrome se met en pause au-dela d'une quinzaine de secondes;
 *  - la voix francaise n'est pas forcement chargee au premier appel;
 *  - impossible de couper la lecture en parlant par-dessus.
 */

type ResultatBrut = { transcript: string; confidence: number };
type ListeResultats = {
  length: number;
  item(index: number): { isFinal: boolean; length: number; item(i: number): ResultatBrut };
};

type EvenementResultat = { resultIndex: number; results: ListeResultats };
type EvenementErreur = { error: string };

type Recognition = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  start: () => void;
  stop: () => void;
  abort: () => void;
  onresult: ((event: EvenementResultat) => void) | null;
  onerror: ((event: EvenementErreur) => void) | null;
  onend: (() => void) | null;
  onstart: (() => void) | null;
};

type FenetreVocale = Window & {
  SpeechRecognition?: new () => Recognition;
  webkitSpeechRecognition?: new () => Recognition;
};

/** Duree de silence apres laquelle on considere que la phrase est terminee. */
const SILENCE_MS = 1500;
/** Au-dela, on coupe: une dictee qui dure est presque toujours un micro oublie. */
const DUREE_MAX_MS = 60_000;
/** Chrome met la synthese en pause au-dela d'environ quinze secondes. */
const REVEIL_SYNTHESE_MS = 8000;
const TAILLE_MORCEAU = 180;

export type MoteurEvenements = {
  /** Texte provisoire, mis a jour pendant que la personne parle. */
  onProvisoire?: (texte: string) => void;
  /** Phrase complete, emise apres un silence. */
  onPhrase?: (texte: string) => void;
  /** L'ecoute a reellement demarre. */
  onDemarrage?: () => void;
  /** L'ecoute est terminee, volontairement ou non. */
  onArret?: () => void;
  /** Erreur a montrer a la personne, deja traduite en francais. */
  onErreur?: (message: string) => void;
  /** La personne s'est mise a parler: sert a couper la lecture en cours. */
  onParoleDetectee?: () => void;
};

export function dicteeDisponible(): boolean {
  if (typeof window === "undefined") return false;
  const f = window as FenetreVocale;
  return Boolean(f.SpeechRecognition || f.webkitSpeechRecognition);
}

export function syntheseDisponible(): boolean {
  return typeof window !== "undefined" && "speechSynthesis" in window;
}

/**
 * Dictee continue. Le moteur du navigateur s'arrete de lui-meme regulierement; tant que la
 * personne n'a pas demande l'arret, on relance. C'est ce redemarrage qui donne l'impression
 * d'une ecoute qui tient dans la duree.
 */
export class MoteurDictee {
  private reconnaissance: Recognition | null = null;
  private voulu = false;
  private minuterieSilence: ReturnType<typeof setTimeout> | null = null;
  private minuterieMax: ReturnType<typeof setTimeout> | null = null;
  private tampon = "";
  private aParle = false;

  constructor(private readonly evenements: MoteurEvenements = {}) {}

  get actif(): boolean {
    return this.voulu;
  }

  demarrer(): boolean {
    if (this.voulu) return true;
    if (!dicteeDisponible()) {
      this.evenements.onErreur?.("La dictee n'est pas disponible dans ce navigateur.");
      return false;
    }
    this.voulu = true;
    this.tampon = "";
    this.aParle = false;
    this.lancerSession();
    this.minuterieMax = setTimeout(() => this.arreter(), DUREE_MAX_MS);
    return true;
  }

  arreter(): void {
    this.voulu = false;
    this.viderMinuteries();
    this.viderTampon();
    try {
      this.reconnaissance?.stop();
    } catch {
      // Le moteur etait deja arrete: sans consequence.
    }
    this.reconnaissance = null;
    this.evenements.onArret?.();
  }

  private lancerSession(): void {
    const f = window as FenetreVocale;
    const Constructeur = f.SpeechRecognition ?? f.webkitSpeechRecognition;
    if (!Constructeur) return;

    const reconnaissance = new Constructeur();
    reconnaissance.lang = "fr-FR";
    reconnaissance.continuous = true;
    reconnaissance.interimResults = true;
    reconnaissance.maxAlternatives = 1;

    reconnaissance.onstart = () => this.evenements.onDemarrage?.();

    reconnaissance.onresult = (evenement) => {
      let provisoire = "";
      for (let i = evenement.resultIndex; i < evenement.results.length; i += 1) {
        const resultat = evenement.results.item(i);
        const texte = resultat.item(0).transcript;
        if (resultat.isFinal) this.tampon = `${this.tampon} ${texte}`.trim();
        else provisoire = `${provisoire} ${texte}`.trim();
      }

      if (!this.aParle && (provisoire || this.tampon)) {
        this.aParle = true;
        this.evenements.onParoleDetectee?.();
      }

      const visible = `${this.tampon} ${provisoire}`.trim();
      if (visible) this.evenements.onProvisoire?.(visible);
      this.armerSilence();
    };

    reconnaissance.onerror = (evenement) => {
      switch (evenement.error) {
        case "no-speech":
        case "aborted":
          return; // banal: le redemarrage de onend suffit
        case "not-allowed":
        case "service-not-allowed":
          this.voulu = false;
          this.evenements.onErreur?.(
            "Le micro est bloque. Autorise-le dans les reglages du navigateur pour ce site.",
          );
          return;
        case "audio-capture":
          this.voulu = false;
          this.evenements.onErreur?.("Aucun micro detecte sur cet appareil.");
          return;
        case "network":
          this.evenements.onErreur?.("La reconnaissance vocale a perdu le reseau.");
          return;
        default:
          this.evenements.onErreur?.("La dictee s'est interrompue. Elle repart.");
      }
    };

    reconnaissance.onend = () => {
      if (!this.voulu) {
        this.evenements.onArret?.();
        return;
      }
      // Arret spontane du moteur: on relance, l'intention d'ecouter tient toujours.
      setTimeout(() => {
        if (this.voulu) this.lancerSession();
      }, 250);
    };

    this.reconnaissance = reconnaissance;
    try {
      reconnaissance.start();
    } catch {
      // Une session tournait encore: le prochain onend relancera.
    }
  }

  private armerSilence(): void {
    if (this.minuterieSilence) clearTimeout(this.minuterieSilence);
    this.minuterieSilence = setTimeout(() => this.viderTampon(), SILENCE_MS);
  }

  private viderTampon(): void {
    const phrase = this.tampon.trim();
    this.tampon = "";
    this.aParle = false;
    if (phrase) this.evenements.onPhrase?.(phrase);
  }

  private viderMinuteries(): void {
    if (this.minuterieSilence) clearTimeout(this.minuterieSilence);
    if (this.minuterieMax) clearTimeout(this.minuterieMax);
    this.minuterieSilence = null;
    this.minuterieMax = null;
  }
}

let voixChoisie: SpeechSynthesisVoice | null = null;
let reveil: ReturnType<typeof setInterval> | null = null;

function choisirVoix(): SpeechSynthesisVoice | null {
  if (!syntheseDisponible()) return null;
  if (voixChoisie) return voixChoisie;
  const voix = window.speechSynthesis.getVoices().filter((v) => v.lang.toLowerCase().startsWith("fr"));
  if (voix.length === 0) return null;
  // Une voix installee sur l'appareil demarre sans latence reseau et ne se coupe pas.
  voixChoisie =
    voix.find((v) => v.localService && /fr-FR/i.test(v.lang)) ??
    voix.find((v) => v.localService) ??
    voix.find((v) => /fr-FR/i.test(v.lang)) ??
    voix[0];
  return voixChoisie;
}

export function prechargerVoix(): void {
  if (!syntheseDisponible()) return;
  choisirVoix();
  window.speechSynthesis.addEventListener("voiceschanged", () => {
    voixChoisie = null;
    choisirVoix();
  });
}

/** Decoupe en morceaux courts: une longue chaine est tronquee par certains moteurs. */
function decouper(texte: string): string[] {
  const phrases = texte.replace(/\s+/g, " ").trim().split(/(?<=[.!?…])\s+/);
  const morceaux: string[] = [];
  let courant = "";
  for (const phrase of phrases) {
    if (`${courant} ${phrase}`.trim().length > TAILLE_MORCEAU && courant) {
      morceaux.push(courant.trim());
      courant = phrase;
    } else {
      courant = `${courant} ${phrase}`.trim();
    }
  }
  if (courant) morceaux.push(courant);
  return morceaux.filter(Boolean);
}

/**
 * Lit un texte a voix haute. La promesse se resout quand la lecture est finie ou interrompue,
 * ce qui permet d'enchainer proprement sur une nouvelle ecoute.
 */
export function lire(texte: string): Promise<void> {
  if (!syntheseDisponible() || !texte.trim()) return Promise.resolve();
  stopperLecture();

  const morceaux = decouper(texte);
  const voix = choisirVoix();

  return new Promise((resoudre) => {
    let index = 0;
    const suivant = () => {
      if (index >= morceaux.length) {
        arreterReveil();
        resoudre();
        return;
      }
      const enonce = new SpeechSynthesisUtterance(morceaux[index]);
      index += 1;
      enonce.lang = "fr-FR";
      enonce.rate = 0.97;
      enonce.pitch = 1;
      if (voix) enonce.voice = voix;
      enonce.onend = suivant;
      enonce.onerror = () => {
        arreterReveil();
        resoudre();
      };
      window.speechSynthesis.speak(enonce);
    };

    // Chrome suspend la synthese au bout d'une quinzaine de secondes: on la relance.
    arreterReveil();
    reveil = setInterval(() => {
      if (window.speechSynthesis.speaking) window.speechSynthesis.resume();
    }, REVEIL_SYNTHESE_MS);

    suivant();
  });
}

function arreterReveil(): void {
  if (reveil) clearInterval(reveil);
  reveil = null;
}

export function stopperLecture(): void {
  if (!syntheseDisponible()) return;
  arreterReveil();
  window.speechSynthesis.cancel();
}

export function lectureEnCours(): boolean {
  return syntheseDisponible() && window.speechSynthesis.speaking;
}
