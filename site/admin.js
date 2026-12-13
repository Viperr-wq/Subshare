// Страница статистики (admin.html). Вход, запросы к серверу и formatPhone, formatTenge,
// formatDate — из script.js. Сервер (GET /admin/stats, /admin/app-payments, /admin/reports, /admin/feedback)
// отдаёт данные только номерам из ADMIN_PHONES — настройка на Render.

const statusText = document.getElementById("status");
const LANGUAGE_NAMES = { ru: "Рус", kk: "Қаз", en: "Eng" };

// Сообщение со ссылкой на вход на главной странице (index.html#login сразу открывает окно входа)
function askToSignIn(text) {
  statusText.textContent = `${text} `;
  const link = document.createElement("a");
  link.href = "index.html#login";
  link.textContent = "Войти через Telegram";
  statusText.append(link);
}

async function loadStats() {
  const session = getSession();
  if (!session) {
    askToSignIn("Войдите на сайте со своим номером, затем откройте эту страницу снова.");
    return;
  }
  let stats;
  try {
    stats = await api("GET", "/admin/stats", null, session.token);
  } catch (e) {
    if (e.status === 401) {
      writeStorage(SESSION_KEY, null); // ключ входа больше не действует
      askToSignIn(e.message);
    } else if (e.status === 403) {
      statusText.textContent =
        `Номера ${session.user.phone} нет в списке команды. ` +
        "Добавьте его в ADMIN_PHONES в настройках сервера на Render (см. DEPLOY.md).";
    } else {
      statusText.textContent = e.message;
    }
    return;
  }

  statusText.textContent = `Вы вошли как ${session.user.name}. Данные на ${new Date().toLocaleString("ru-RU")}.`;
  document.getElementById("accounts").textContent = stats.accounts;
  document.getElementById("invited").textContent = stats.invited;
  document.getElementById("groups").textContent = stats.groups;

  // textContent, а не innerHTML: имена приходят из Telegram, в них может быть что угодно
  const rows = document.getElementById("clients");
  for (const client of stats.clients) {
    const row = rows.insertRow();
    for (const value of [
      client.name,
      formatPhone(client.phone),
      client.email || "—",
      LANGUAGE_NAMES[client.language] || client.language,
      client.groups,
    ]) {
      row.insertCell().textContent = value;
    }
  }
  document.getElementById("stats").hidden = false;
  loadAppPayments();
  loadReports();
  loadFeedback();
}

// ---------- Оплата приложения для Android ----------

const APP_STATUS = { sent: "ждёт проверки", paid: "пришло ✓", rejected: "не пришло" };

async function loadAppPayments() {
  const empty = document.getElementById("app-empty");
  let data;
  try {
    data = await api("GET", "/admin/app-payments", null, getSession().token);
  } catch (e) {
    empty.textContent = e.message;
    empty.hidden = false;
    return;
  }
  document.getElementById("app-waiting").textContent = data.waiting;
  document.getElementById("app-paid").textContent = data.paid_count;
  document.getElementById("app-payers").textContent = data.payers;
  document.getElementById("app-total").textContent = formatTenge(data.paid_total);

  // textContent, а не innerHTML: имена приходят из Telegram, в них может быть что угодно
  const rows = document.getElementById("app-payments");
  rows.replaceChildren();
  for (const payment of data.payments) {
    const row = rows.insertRow();
    for (const value of [
      payment.user_name,
      formatPhone(payment.phone),
      formatTenge(payment.amount),
      new Date(payment.created_at).toLocaleString("ru-RU", { dateStyle: "short", timeStyle: "short" }),
      formatDate(payment.paid_until),
      APP_STATUS[payment.status] || payment.status,
    ]) {
      row.insertCell().textContent = value;
    }
    // «Пришло» — и для перевода, который сначала не нашли: деньги могли прийти позже
    const actions = row.insertCell();
    if (payment.status !== "paid") actions.append(appPaymentButton("Пришло", "confirm", payment));
    if (payment.status === "sent") actions.append(appPaymentButton("Не пришло", "reject", payment));
  }
  empty.textContent = "Оплат пока нет.";
  empty.hidden = data.payments.length > 0;
}

function appPaymentButton(title, action, payment) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = action === "confirm" ? "btn btn-small" : "btn btn-light btn-small";
  button.textContent = title;
  button.addEventListener("click", () => {
    if (action === "reject" && !confirm(`${payment.user_name}: перевод не нашли? Человеку придёт сообщение.`)) return;
    whileBusy(button, async () => {
      try {
        await api("POST", `/admin/app-payments/${payment.id}/${action}`, null, getSession().token);
      } catch (e) {
        alert(e.message);
      }
      await loadAppPayments();
    });
  });
  return button;
}

// ---------- Жалобы из «Поиска людей» ----------

const REPORT_REASONS = {
  fraud: "мошенничество",
  spam: "спам или реклама",
  rude: "грубость",
  other: "другое",
};

async function loadReports() {
  const empty = document.getElementById("reports-empty");
  let reports;
  try {
    reports = await api("GET", "/admin/reports", null, getSession().token);
  } catch (e) {
    empty.textContent = e.message;
    empty.hidden = false;
    return;
  }
  document.getElementById("reports-open").textContent = reports.filter((r) => !r.resolved).length;

  // textContent, а не innerHTML: имена и тексты пишут сами люди, в них может быть что угодно
  const rows = document.getElementById("reports");
  rows.replaceChildren();
  for (const report of reports) {
    const row = rows.insertRow();
    for (const value of [
      new Date(report.created_at).toLocaleString("ru-RU", { dateStyle: "short", timeStyle: "short" }),
      report.from_name,
      `${report.user_name}, ${formatPhone(report.user_phone)}`,
      REPORT_REASONS[report.reason] || report.reason,
    ]) {
      row.insertCell().textContent = value;
    }
    const details = row.insertCell();
    details.className = "report-details";
    details.textContent = report.details || "—";
    row.insertCell().textContent = report.resolved ? "разобрались ✓" : "ждёт разбора";

    const actions = row.insertCell();
    if (report.listing_id) actions.append(reportButton("Удалить анкету", "delete", report));
    if (!report.resolved) actions.append(reportButton("Разобрались", "resolve", report));
  }
  empty.textContent = "Жалоб пока нет.";
  empty.hidden = reports.length > 0;
}

// «Удалить анкету» — анкета пропадает из «Поиска», жалобы на неё отмечаются разобранными;
// «Разобрались» — жалоба уходит из «ждут разбора»
function reportButton(title, action, report) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = action === "delete" ? "btn btn-small" : "btn btn-light btn-small";
  button.textContent = title;
  button.addEventListener("click", () => {
    if (action === "delete" && !confirm(`Удалить анкету человека ${report.user_name}? Её больше никто не увидит.`)) return;
    whileBusy(button, async () => {
      try {
        if (action === "delete") {
          await api("DELETE", `/admin/listings/${report.listing_id}`, null, getSession().token);
        } else {
          await api("POST", `/admin/reports/${report.id}/resolve`, null, getSession().token);
        }
      } catch (e) {
        alert(e.message);
      }
      await loadReports();
    });
  });
  return button;
}

// ---------- Отзывы ----------

const FEEDBACK_SOURCES = { site: "сайт", app: "приложение" };

async function loadFeedback() {
  const empty = document.getElementById("feedback-empty");
  let data;
  try {
    data = await api("GET", "/admin/feedback", null, getSession().token);
  } catch (e) {
    empty.textContent = e.message;
    empty.hidden = false;
    return;
  }
  document.getElementById("feedback-count").textContent = data.count;
  document.getElementById("feedback-average").textContent =
    data.average === null ? "—" : String(data.average).replace(".", ",");

  // textContent, а не innerHTML: текст отзыва пишет кто угодно
  const rows = document.getElementById("feedback");
  rows.replaceChildren();
  for (const item of data.items) {
    // Кто: имя и телефон, если человек вошёл в аккаунт, иначе — контакт, который оставил гость
    const author = item.user_name
      ? [item.user_name, item.user_phone && formatPhone(item.user_phone)].filter(Boolean).join(", ")
      : `гость${item.contact ? `: ${item.contact}` : ""}`;
    const row = rows.insertRow();
    for (const value of [
      new Date(item.created_at).toLocaleString("ru-RU", { dateStyle: "short", timeStyle: "short" }),
      "★".repeat(item.stars) + "☆".repeat(5 - item.stars),
      item.text || "—",
      author,
      FEEDBACK_SOURCES[item.source] || item.source,
    ]) {
      row.insertCell().textContent = value;
    }
    row.cells[2].className = "report-details";
  }
  empty.textContent = "Отзывов пока нет.";
  empty.hidden = data.items.length > 0;
}

loadStats();
