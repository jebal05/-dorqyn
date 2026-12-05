const page = document.getElementById("page");
const lede = document.getElementById("lede");
let rows = [];
let filter = "tous";

function scoreCard(score, bucket) {
  const card = document.createElement("article");
  card.className = "card";
  const letter = document.createElement("p");
  letter.className = "letter";
  letter.textContent = score;
  const name = document.createElement("p");
  name.className = "name";
  name.textContent = SCORE_NAME[score];
  const rate = document.createElement("p");
  rate.className = "stat";
  const avg = document.createElement("p");
  avg.className = "stat";
  const detail = document.createElement("p");
  detail.className = "tiny";
  if (!bucket.plans) {
    rate.textContent = "Pas encore de plan";
    avg.textContent = "Le taux apparaîtra ici";
    detail.textContent = "Aucun plan de ce score pour l'instant.";
  } else {
    const strong = document.createElement("b");
    strong.textContent = fmtPct(bucket.win_rate);
    rate.append(strong, document.createTextNode(" de TP"));
    avg.textContent = `R moyen ${fmtR(bucket.avg_r)}`;
    detail.textContent = `${bucket.plans} plans · TP ${bucket.tp} · SL ${bucket.sl} · expirés ${bucket.expire} · en cours ${bucket.en_cours}`;
  }
  card.append(letter, name, rate, avg, detail);
  return card;
}

function render(data) {
  page.replaceChildren();
  const intro = document.createElement("p");
  intro.className = "lede";
  intro.textContent = data.sample_note;
  page.append(intro);

  const cards = document.createElement("section");
  cards.className = "cards";
  ["A", "B", "C"].forEach((score) => cards.append(scoreCard(score, data.stats.by_score[score])));
  page.append(cards);

  const frames = data.stats.by_timeframe || {};
  const frameNames = Object.keys(frames);
  if (frameNames.length) {
    const strip = document.createElement("div");
    strip.className = "chips";
    frameNames.forEach((tf) => {
      const chip = document.createElement("span");
      chip.className = "chip";
      chip.textContent = `${tf} · ${fmtPct(frames[tf].win_rate)} · ${fmtR(frames[tf].avg_r)}`;
      strip.append(chip);
    });
    page.append(strip);
  }

  const filters = document.createElement("div");
  filters.className = "filters";
  ["tous", "A", "B", "C"].forEach((key) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = key === "tous" ? "Tous" : `Score ${key}`;
    button.setAttribute("aria-pressed", String(filter === key));
    button.addEventListener("click", () => {
      filter = key;
      render(data);
    });
    filters.append(button);
  });
  page.append(filters);

  const list = document.createElement("div");
  list.className = "ledger";
  const visible = rows.filter((row) => filter === "tous" || row.score === filter);
  if (!visible.length) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = rows.length
      ? "Aucun plan pour ce filtre."
      : "Aucun plan d'analyse pour l'instant. Demande-en un dans le chat : il sera horodaté ici, puis noté quand les bougies suivantes seront là.";
    list.append(empty);
  }
  visible.forEach((row) => list.append(rowCard(row)));
  page.append(list);

  const method = document.createElement("p");
  method.className = "method";
  method.textContent = data.method;
  page.append(method);
}

function rowCard(row) {
  const art = document.createElement("article");
  art.className = "row";
  const top = document.createElement("div");
  top.className = "row-top";
  const left = document.createElement("div");
  const badge = document.createElement("span");
  badge.className = "badge";
  badge.textContent = row.score;
  const when = document.createElement("div");
  when.className = "tiny";
  const origin = row.origin === "echantillon" ? "Échantillon" : "Chat";
  when.textContent = `${row.created_at_paris} · ${row.timeframe} · ${origin}`;
  left.append(badge, when);
  const outcome = document.createElement("span");
  outcome.className = `outcome ${row.outcome || "en_cours"}`;
  outcome.textContent = `${OUTCOME_LABEL[row.outcome] || row.outcome} · ${fmtR(row.r_result)}`;
  top.append(left, outcome);

  const mid = document.createElement("p");
  mid.className = "prices";
  const side = row.direction === "achat" ? "Achat" : "Vente";
  const kind = row.order_type === "marché" ? "marché" : row.order_type;
  mid.textContent = `${side} ${kind} · entrée ${fmtPrice(row.entry)} · SL ${fmtPrice(row.stop_loss)} · TP ${fmtPrice(row.take_profit)}`;

  const reason = document.createElement("p");
  reason.className = "tiny";
  reason.textContent = row.outcome_note || row.reason;
  art.append(top, mid, reason);
  return art;
}

async function load() {
  try {
    const response = await fetch("/api/resultats");
    if (!response.ok) throw new Error("http");
    const data = await response.json();
    rows = data.rows || [];
    render(data);
  } catch {
    lede.textContent = "";
    page.replaceChildren();
    const error = document.createElement("p");
    error.className = "error";
    error.textContent = "Le suivi ne s'est pas chargé. Réessaie dans un instant.";
    const retry = document.createElement("button");
    retry.type = "button";
    retry.textContent = "Réessayer";
    retry.addEventListener("click", load);
    page.append(error, retry);
  }
}

load();
