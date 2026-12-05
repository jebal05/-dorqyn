const SETTINGS_KEY = "dorqyn.settings.v1";
const PROFIL_KEY = "dorqyn.profil";

const OUTCOME_LABEL = {
  tp: "TP touché",
  sl: "SL touché",
  expire: "Expiré",
  en_cours: "En cours",
  non_suivi: "Non suivi (démo)",
};

const SCORE_NAME = { A: "Complet", B: "Partiel", C: "Faible" };

function loadSettings() {
  const defaults = {
    capital: "",
    riskMode: "eur",
    riskValue: 50,
    rMultiple: 2,
    eurusd: 1.087,
  };
  try {
    return { ...defaults, ...JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}") };
  } catch {
    return defaults;
  }
}

function saveSettings(settings) {
  localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
}

function profilId() {
  let id = localStorage.getItem(PROFIL_KEY);
  if (!id) {
    id = (crypto.randomUUID ? crypto.randomUUID() : String(Date.now())).replace(/-/g, "").slice(0, 24);
    localStorage.setItem(PROFIL_KEY, id);
  }
  return id;
}

const priceFmt = new Intl.NumberFormat("fr-FR", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

function fmtPrice(value) {
  return priceFmt.format(value);
}

function fmtR(value) {
  if (value === null || value === undefined) return "—";
  const sign = value > 0 ? "+" : "";
  return sign + priceFmt.format(value) + " R";
}

function fmtPct(value) {
  if (value === null || value === undefined) return "—";
  return priceFmt.format(value * 100) + " %";
}

function riskLabel(settings) {
  const r = String(settings.rMultiple).replace(".", ",");
  if (settings.riskMode === "percent") {
    return `Risque ${String(settings.riskValue).replace(".", ",")} % · ${r}R`;
  }
  return `Risque ${String(settings.riskValue).replace(".", ",")} € · ${r}R`;
}

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}
