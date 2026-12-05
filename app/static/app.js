const TFS = ["M1", "M5", "M15", "M30", "H1", "H4", "D1"];
const thread = document.getElementById("thread");
const form = document.getElementById("form");
const box = document.getElementById("box");
const send = document.getElementById("send");
const tfs = document.getElementById("tfs");
const riskBtn = document.getElementById("riskBtn");
const sheet = document.getElementById("sheet");
const settingsForm = document.getElementById("settings");
let settings = loadSettings();
let busy = false;

riskBtn.textContent = riskLabel(settings);

TFS.forEach((tf) => {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = tf;
  button.addEventListener("click", () => {
    submitText(`Donne-moi une entrée sur l'or en ${tf}`);
  });
  tfs.append(button);
});

function scrollDown() {
  thread.scrollTop = thread.scrollHeight;
}

function addBubble(role, text, plan, stamp) {
  const item = document.createElement("div");
  item.className = `msg ${role}`;
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  const paragraph = document.createElement("p");
  paragraph.textContent = text;
  bubble.append(paragraph);
  if (plan) bubble.append(planCard(plan));
  item.append(bubble);
  if (stamp) {
    const time = document.createElement("time");
    time.textContent = stamp;
    item.append(time);
  }
  thread.append(item);
  scrollDown();
  return item;
}

function planCard(plan) {
  const art = document.createElement("article");
  art.className = `plan score-${plan.score.toLowerCase()} dir-${plan.direction}`;
  const head = document.createElement("div");
  head.className = "plan-head";
  const badge = document.createElement("p");
  badge.className = "score";
  badge.textContent = plan.score;
  const meta = document.createElement("div");
  const kicker = document.createElement("p");
  kicker.className = "kicker";
  kicker.textContent = `${plan.score_label} · ${plan.timeframe}`;
  const dir = document.createElement("p");
  dir.className = "dir";
  dir.textContent = `${plan.direction_label} · ${plan.order_label}`;
  meta.append(kicker, dir);
  head.append(badge, meta);
  art.append(head);

  const grid = document.createElement("div");
  grid.className = "grid";
  const rows = [
    ["Entrée", fmtPrice(plan.entry)],
    ["Stop", fmtPrice(plan.stop_loss)],
    ["Objectif", `${fmtPrice(plan.take_profit)} · ${String(plan.r_multiple).replace(".", ",")}R`],
    ["Lot", `${fmtPrice(plan.lot)} · risque ${fmtPrice(plan.risk_eur)} €`],
  ];
  rows.forEach(([label, value]) => {
    const name = document.createElement("span");
    name.textContent = label;
    const number = document.createElement("strong");
    number.textContent = value;
    grid.append(name, number);
  });
  art.append(grid);

  if (plan.understood) {
    const understood = document.createElement("p");
    understood.className = "tiny";
    understood.textContent = plan.understood;
    art.append(understood);
  }
  const reason = document.createElement("p");
  reason.className = "reason";
  reason.textContent = plan.reason;
  art.append(reason);
  if (plan.confluences && plan.confluences.length) {
    const chips = document.createElement("div");
    chips.className = "chips";
    plan.confluences.forEach((item) => {
      const chip = document.createElement("span");
      chip.className = "chip";
      chip.textContent = item;
      chips.append(chip);
    });
    art.append(chips);
  }
  (plan.warnings || []).forEach((warning) => {
    const line = document.createElement("p");
    line.className = "warn";
    line.textContent = warning;
    art.append(line);
  });
  const source = document.createElement("p");
  source.className = plan.is_demo ? "source demo" : "source";
  source.textContent = plan.source_label || "";
  art.append(source);
  if (plan.expiry_paris) {
    const until = document.createElement("p");
    until.className = "tiny";
    until.textContent = `Suivi jusqu'au ${plan.expiry_paris}`;
    art.append(until);
  }
  const link = document.createElement("p");
  link.className = "tiny";
  const anchor = document.createElement("a");
  anchor.href = "/resultats";
  anchor.textContent = "Ce plan rejoint l'historique public.";
  link.append(anchor);
  art.append(link);
  return art;
}

function setBusy(value) {
  busy = value;
  send.disabled = value;
  box.disabled = value;
  tfs.querySelectorAll("button").forEach((button) => {
    button.disabled = value;
  });
}

async function submitText(text) {
  const clean = text.trim();
  if (!clean || busy) return;
  setBusy(true);
  addBubble("user", clean, null, "");
  const typing = addBubble("assistant", "", null, "");
  typing.querySelector("p").remove();
  const dots = document.createElement("div");
  dots.className = "dots";
  dots.innerHTML = "<i></i><i></i><i></i>";
  typing.querySelector(".bubble").prepend(dots);
  box.value = "";
  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: clean,
        profil_id: profilId(),
        risk_mode: settings.riskMode,
        risk_value: Number(settings.riskValue),
        capital_eur: settings.capital ? Number(String(settings.capital).replace(",", ".")) : null,
        r_multiple: Number(settings.rMultiple),
        eurusd: Number(settings.eurusd),
      }),
    });
    if (!response.ok) throw new Error("réponse");
    const data = await response.json();
    typing.remove();
    addBubble(
      "assistant",
      data.assistant.text,
      data.assistant.plan,
      data.assistant.created_at_paris,
    );
  } catch {
    typing.remove();
    addBubble("assistant", "Je n'arrive pas à répondre pour le moment. Réessaie dans un instant.", null, "");
  } finally {
    setBusy(false);
    box.focus();
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  submitText(box.value);
});

riskBtn.addEventListener("click", () => {
  sheet.hidden = false;
});
sheet.addEventListener("click", (event) => {
  if (event.target === sheet) sheet.hidden = true;
});

const modeEur = document.getElementById("modeEur");
const modePct = document.getElementById("modePct");
function paintMode() {
  modeEur.setAttribute("aria-pressed", String(settings.riskMode === "eur"));
  modePct.setAttribute("aria-pressed", String(settings.riskMode === "percent"));
}
modeEur.addEventListener("click", () => {
  settings.riskMode = "eur";
  paintMode();
});
modePct.addEventListener("click", () => {
  settings.riskMode = "percent";
  paintMode();
});

function fillSettings() {
  document.getElementById("capital").value = settings.capital;
  document.getElementById("riskValue").value = settings.riskValue;
  document.getElementById("rMultiple").value = settings.rMultiple;
  document.getElementById("eurusd").value = settings.eurusd;
  paintMode();
}
fillSettings();

settingsForm.addEventListener("submit", (event) => {
  event.preventDefault();
  settings = {
    ...settings,
    capital: document.getElementById("capital").value.trim(),
    riskValue: Number(String(document.getElementById("riskValue").value).replace(",", ".")),
    rMultiple: Number(String(document.getElementById("rMultiple").value).replace(",", ".")),
    eurusd: Number(String(document.getElementById("eurusd").value).replace(",", ".")),
  };
  saveSettings(settings);
  riskBtn.textContent = riskLabel(settings);
  sheet.hidden = true;
});

async function restore() {
  try {
    const response = await fetch(`/api/conversation?profil_id=${encodeURIComponent(profilId())}`);
    if (!response.ok) throw new Error("fil");
    const data = await response.json();
    if (!data.messages.length) {
      addBubble(
        "assistant",
        "Demande une idée de trade sur l'or. « Une entrée H1 », ou « donne-moi une entrée en M15 ». Je lis le marché et je réponds par un plan d'analyse. Sur iPhone : Partager, puis Sur l'écran d'accueil.",
        null,
        "",
      );
      return;
    }
    data.messages.forEach((message) => {
      addBubble(message.role, message.text, message.plan, message.created_at_paris);
    });
  } catch {
    addBubble("assistant", "Le journal local ne s'ouvre pas. Tu peux quand même demander un plan.", null, "");
  }
}

restore();
