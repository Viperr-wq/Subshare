// Сайт SubShare: языки, вход через Telegram, ссылки на приложение, оплата приложения для Android,
// отзыв и Google Analytics. Этот файл подключают все страницы: index.html, brand.html и admin.html.

// На своём компьютере сайт работает с локальным сервером (fastapi dev) и приложением (npx expo start)
const LOCAL = ["localhost", "127.0.0.1"].includes(location.hostname);
const API_URL = LOCAL ? "http://127.0.0.1:8000" : "https://subshare-kz-api.onrender.com";
// Веб-версия приложения. На хостинге она на том же адресе, что и сайт (/app/), поэтому
// вход на сайте сохраняется и в ней: у них общая память браузера (localStorage)
const APP_URL = LOCAL ? "http://localhost:8081/" : "/app/";
// Файл для Android из последнего выпуска на GitHub — как в mobile/lib/updates.js
const APK_URL = "https://github.com/Viperr-wq/Subshare/releases/latest/download/SubShare.apk";
// Ключи в памяти браузера — те же, что у приложения (mobile/lib/auth.js и mobile/lib/i18n.js)
const SESSION_KEY = "subshare.session"; // { token, user }
const LANGUAGE_KEY = "subshare.language";
const LANGUAGES = ["ru", "kk", "en"];

// ---------- Google Analytics ----------
// Идентификатор потока GA4 вида G-XXXXXXXXXX — как его получить, написано в DEPLOY.md (шаг 11).
// Пока он пустой, аналитика выключена. На своём компьютере и на странице статистики она не работает.
const GA_ID = "G-KMZ7EYF8B0";
const TRACKING = Boolean(GA_ID) && !LOCAL && !location.pathname.endsWith("admin.html");

window.dataLayer = window.dataLayer || [];
function gtag() {
  window.dataLayer.push(arguments); // так требует Google: в очередь кладётся именно arguments
}
if (TRACKING) {
  const script = document.createElement("script");
  script.async = true;
  script.src = `https://www.googletagmanager.com/gtag/js?id=${GA_ID}`;
  document.head.append(script);
  gtag("js", new Date());
  gtag("config", GA_ID);
}

// Событие для отчётов Google Analytics: вход, оплата, скачивание APK, отзыв
function track(name, params = {}) {
  if (TRACKING) gtag("event", name, params);
}

// ---------- Языки ----------

let language = readStorage(LANGUAGE_KEY) || browserLanguage();
if (!LANGUAGES.includes(language)) language = "ru";

// Язык браузера, если это казахский или английский. Иначе — русский
function browserLanguage() {
  const code = (navigator.language || "").slice(0, 2).toLowerCase();
  return code === "kk" || code === "en" ? code : "ru";
}

// Как t() в приложении: русский текст → перевод из translations.js. Нет перевода — русский
function t(text, values) {
  const translation = language === "ru" ? null : TRANSLATIONS[text]?.[language === "kk" ? 0 : 1];
  let result = translation || text;
  for (const [key, value] of Object.entries(values || {})) {
    result = result.split(`{${key}}`).join(String(value));
  }
  return result;
}

// Тексты, которые собирает script.js (цена, «оплачено до …»), при смене языка пишутся заново:
// сюда кладём функции, которые их обновляют
const languageListeners = [];

// Запоминаем русский текст каждого элемента с data-t: он же — ключ перевода
const texts = [...document.querySelectorAll("[data-t]")].map((el) => [
  el,
  el.innerHTML.trim().replace(/\s+/g, " "),
]);
// У картинок с data-t-alt переводится подпись alt (её читает экранный диктор и поисковики)
const altTexts = [...document.querySelectorAll("[data-t-alt]")].map((el) => [el, el.alt]);

function setLanguage(code) {
  language = code;
  document.documentElement.lang = code;
  for (const [el, russian] of texts) el.innerHTML = t(russian);
  for (const [el, russian] of altTexts) el.alt = t(russian);
  for (const update of languageListeners) update();
  for (const button of document.querySelectorAll("[data-lang]")) {
    button.setAttribute("aria-pressed", String(button.dataset.lang === code));
  }
}

for (const button of document.querySelectorAll("[data-lang]")) {
  button.addEventListener("click", () => {
    setLanguage(button.dataset.lang);
    writeStorage(LANGUAGE_KEY, button.dataset.lang); // приложение откроется на этом же языке
  });
}

// ---------- Память браузера и сервер ----------

// В приватном режиме браузер может запретить память — тогда просто ничего не запоминаем
function readStorage(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeStorage(key, value) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    // не страшно
  }
}

function getSession() {
  try {
    return JSON.parse(readStorage(SESSION_KEY));
  } catch {
    return null;
  }
}

// Запрос к серверу SubShare. Ошибка — исключение с текстом от сервера (он пишет на языке сайта)
async function api(method, path, body, token) {
  const headers = { "Accept-Language": language };
  if (body) headers["Content-Type"] = "application/json";
  if (token) headers.Authorization = `Bearer ${token}`;
  let response;
  try {
    response = await fetch(API_URL + path, {
      method,
      headers,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw apiError(t("Нет связи с сервером. Проверьте интернет и попробуйте ещё раз."), 0);
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const text = typeof data.detail === "string" ? data.detail : t("Что-то пошло не так. Попробуйте ещё раз.");
    throw apiError(text, response.status);
  }
  return data;
}

function apiError(message, status) {
  const error = new Error(message);
  error.status = status;
  return error;
}

// ---------- Ссылки и кнопки «Войти» ----------

for (const link of document.querySelectorAll("[data-app]")) link.href = APP_URL + link.dataset.app;
for (const link of document.querySelectorAll("[data-apk]")) link.href = APK_URL;

// Вошли — кнопки «Войти» и «Создать аккаунт» превращаются в «Открыть SubShare» (см. style.css)
function showSignedIn() {
  document.body.classList.toggle("signed-in", Boolean(getSession()));
}

for (const button of document.querySelectorAll("[data-login]")) {
  button.addEventListener("click", () => {
    if (getSession()) location.href = APP_URL;
    else openLogin();
  });
}

// ---------- Вход через Telegram ----------
// Как в приложении (mobile/app/welcome.js):
//   1. сервер выдаёт секретный код и ссылку на бота;
//   2. человек открывает бота и нажимает «Поделиться номером»;
//   3. бот присылает код из 6 цифр — человек вводит его здесь и получает ключ входа.

const dialog = document.getElementById("login");
let step = null; // loading | waiting | done | error
let attempt = 0; // номер попытки входа: ответы на старые попытки не нужны
let loginCode = null; // секретный код входа: с ним и с кодом из бота сервер выдаст ключ
let retryAction = null; // что сделает «Попробовать ещё раз»: снова вход или снова проверка оплаты
// Оплата приложения для Android (раздел внизу файла)
let pricing = null; // { enabled, price } с сервера; null — ещё не знаем
let access = null; // оплачено ли у того, кто вошёл (ответ GET /me/app-access)
let afterLogin = null; // "download" — после входа продолжить скачивание
let loginMethod = "telegram"; // как входят — для аналитики: telegram, email или demo

function openLogin() {
  // Ждём бота или вводят почту — продолжаем с того же места. Иначе — выбор способа
  if (!["waiting", "email", "code"].includes(step)) showStep("choose");
  // Пришли с кнопки «Скачать»: объясняем, зачем входить
  document.getElementById("login-for-download").hidden = afterLogin !== "download";
  if (!dialog.open) dialog.showModal();
}

function showStep(name) {
  step = name;
  for (const part of dialog.querySelectorAll("[data-step]")) part.hidden = part.dataset.step !== name;
}

// retry — что сделает «Попробовать ещё раз»: обычно снова вход через Telegram
function showError(message, retry = startLogin) {
  document.getElementById("login-error").textContent = message;
  document.getElementById("login-demo").hidden = !(LOCAL && retry === startLogin);
  retryAction = retry;
  showStep("error");
}

async function startLogin() {
  const current = ++attempt;
  loginMethod = "telegram";
  showStep("loading");
  try {
    const login = await api("POST", "/login/telegram");
    if (current !== attempt) return;
    document.getElementById("login-link").href = login.url;
    showQr(login.url);
    loginCode = login.code;
    pinForm.reset();
    showFormError("pin-error", null);
    showStep("waiting");
  } catch (e) {
    if (current === attempt) showError(e.message);
  }
}

// Код из бота → ключ входа
const pinForm = document.getElementById("pin-form");
pinForm?.addEventListener("submit", (event) => {
  event.preventDefault();
  const pin = new FormData(pinForm).get("pin").replace(/\D/g, "");
  if (pin.length !== 6) {
    showFormError("pin-error", t("Введите 6 цифр из Telegram"));
    return;
  }
  whileBusy(event.submitter || pinForm.querySelector("[type=submit]"), async () => {
    try {
      finishLogin(await api("POST", "/login/telegram/check", { code: loginCode, pin }));
    } catch (e) {
      // Вход устарел (прошло 10 минут) или код 5 раз ввели неверно — начинать нужно заново
      if (e.status === 410) showError(e.message);
      else showFormError("pin-error", e.message);
    }
  });
});

// Вход готов: запоминаем ключ там же, где его ищет веб-версия приложения
function finishLogin({ token, user }) {
  writeStorage(SESSION_KEY, JSON.stringify({ token, user }));
  // Регистрация по почте — всегда новый аккаунт; вход через Telegram — новый или нет, не знаем
  track(loginMethod === "email" ? "sign_up" : "login", { method: loginMethod });
  showSignedIn();
  document.getElementById("login-name").textContent = user.name; // textContent: имя из Telegram — не HTML
  loadAccess();
  if (afterLogin === "download") {
    startDownload(); // входили, чтобы скачать приложение, — сразу к оплате
    return;
  }
  showStep("done");
  if (!dialog.open) dialog.showModal();
}

// QR-код со ссылкой на бота — для компьютера: навести камеру телефона, где установлен Telegram.
// На телефоне код не нужен. Библиотека qrcode-generator подключена в index.html
function showQr(url) {
  const figure = document.getElementById("login-qr");
  const desktop = matchMedia("(hover: hover) and (pointer: fine)").matches;
  figure.hidden = !(desktop && window.qrcode);
  if (figure.hidden) return;
  const qr = qrcode(0, "M");
  qr.addData(url);
  qr.make();
  document.getElementById("qr-image").innerHTML = qr.createSvgTag({ cellSize: 4, margin: 0, scalable: true });
}

if (dialog) {
  for (const button of dialog.querySelectorAll("[data-close]")) {
    button.addEventListener("click", () => dialog.close());
  }
  // Щелчок по затемнению вокруг окна тоже закрывает его
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
  // Окно закрыли — скачивание после входа больше не ждём
  dialog.addEventListener("close", () => {
    afterLogin = null;
  });
  document.getElementById("login-retry").addEventListener("click", () => retryAction());
  document.getElementById("login-demo").addEventListener("click", async () => {
    loginMethod = "demo";
    try {
      finishLogin(await api("POST", "/login", { phone: "+77010000001", password: "demo2026" }));
    } catch (e) {
      showError(e.message);
    }
  });
  // Ссылка …/#login сразу открывает окно входа (на неё ведёт страница статистики)
  if (location.hash === "#login" && !getSession()) openLogin();
}

// ---------- Регистрация по почте ----------
// Как в приложении (mobile/app/email.js): данные → сервер присылает на почту код →
// человек вводит код → аккаунт готов. Вход по почте и смена пароля — в приложении (/app/email).

const EMAIL_PATTERN = /^[^@\s]+@[^@\s]+\.[^@\s]+$/; // как на сервере (app/schemas.py)
const emailForm = document.getElementById("email-form");
const codeForm = document.getElementById("code-form");
let registration = null; // данные формы: с ними же просим код ещё раз

// «8 701 234 56 78», «+7 (701) 234-56-78» → «+77012345678». Не номер +7 — null
function normalizePhone(text) {
  let digits = String(text).replace(/\D/g, "");
  if (digits.length === 11 && (digits[0] === "7" || digits[0] === "8")) digits = digits.slice(1);
  return digits.length === 10 ? `+7${digits}` : null;
}

function showFormError(id, message) {
  const element = document.getElementById(id);
  element.textContent = message || "";
  element.hidden = !message;
}

// Пока ждём сервер, кнопка неактивна — чтобы не отправить форму дважды
async function whileBusy(button, action) {
  button.disabled = true;
  try {
    await action();
  } finally {
    button.disabled = false;
  }
}

// Просит сервер прислать код на почту из registration. Ошибку показывает в errorId
async function sendCode(errorId) {
  showFormError(errorId, null);
  try {
    await api("POST", "/register/email", registration);
    return true;
  } catch (e) {
    showFormError(errorId, e.message);
    return false;
  }
}

if (emailForm) {
  document.getElementById("choose-telegram").addEventListener("click", startLogin);
  document.getElementById("choose-email").addEventListener("click", () => {
    showStep("email");
    emailForm.querySelector("input").focus();
  });

  emailForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const form = new FormData(emailForm);
    const data = {
      name: form.get("name").trim(),
      email: form.get("email").trim(),
      phone: normalizePhone(form.get("phone")),
      password: form.get("password"),
    };
    let problem = null;
    if (!data.name) problem = t("Введите имя");
    else if (!EMAIL_PATTERN.test(data.email)) problem = t("Проверьте адрес почты");
    else if (!data.phone) problem = t("Номер — 10 цифр после +7");
    else if (data.password.length < 8) problem = t("Пароль — не короче 8 символов");
    if (problem) {
      showFormError("email-error", problem);
      return;
    }
    whileBusy(event.submitter || emailForm.querySelector("[type=submit]"), async () => {
      registration = data;
      if (!(await sendCode("email-error"))) return;
      const sent = t("Мы отправили код на {email}. Если письма нет, проверьте папку «Спам».", { email: data.email });
      document.getElementById("code-sent").textContent = sent;
      codeForm.reset();
      showFormError("code-error", null);
      showStep("code");
      codeForm.querySelector("input").focus();
    });
  });

  codeForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const code = new FormData(codeForm).get("code").replace(/\D/g, "");
    if (code.length !== 6) {
      showFormError("code-error", t("Введите 6 цифр из письма"));
      return;
    }
    whileBusy(event.submitter || codeForm.querySelector("[type=submit]"), async () => {
      loginMethod = "email";
      try {
        finishLogin(await api("POST", "/register/email/confirm", { email: registration.email, code }));
      } catch (e) {
        showFormError("code-error", e.message);
      }
    });
  });

  const resend = document.getElementById("code-resend");
  resend.addEventListener("click", () =>
    whileBusy(resend, async () => {
      if (!(await sendCode("code-error"))) return;
      const sent = t("Отправили новый код на {email}. Если письма нет, проверьте папку «Спам».", { email: registration.email });
      document.getElementById("code-sent").textContent = sent;
    })
  );
  document.getElementById("code-back").addEventListener("click", () => showStep("email"));
}

// ---------- Оплата приложения для Android ----------
// Приложение для Android платное: человек переводит цену месяца команде на Kaspi по номеру
// и нажимает «Я перевёл». Команда проверяет перевод на admin.html, и только после её
// подтверждения сервер разрешает скачать APK (can_download).
// Оплата привязана к аккаунту, поэтому сначала нужно войти. На сервере не задан номер
// (KASPI_PHONE, на своём компьютере) — оплата выключена и APK скачивается сразу.

// 490 → «490 ₸», 1500 → «1 500 ₸» — как format_tenge на сервере. Пробелы неразрывные (\u00a0):
// сумма не разорвётся на две строки
function formatTenge(amount) {
  return `${String(amount).replace(/\B(?=(\d{3})+(?!\d))/g, "\u00a0")}\u00a0₸`;
}

// «2026-12-31» → «31.12.2026»
function formatDate(isoDate) {
  return isoDate.split("-").reverse().join(".");
}

// +77011234567 → +7 701 123 45 67
function formatPhone(phone) {
  return phone.replace(/^\+7(\d{3})(\d{3})(\d{2})(\d{2})$/, "+7 $1 $2 $3 $4");
}

// Цена с сервера (APP_PRICE): на странице она уже написана текстом, а здесь — на случай,
// если цену поменяли на сервере. Узнаём её без входа
async function loadPricing() {
  try {
    pricing = await api("GET", "/pricing");
  } catch {
    return; // сервер ещё просыпается или нет сети — цену узнаем, когда нажмут «Скачать»
  }
  for (const element of document.querySelectorAll("[data-price]")) {
    element.textContent = formatTenge(pricing.price);
  }
}

// Под кнопкой: «Оплачено до …» и «Продлить на месяц» — у тех, кто вошёл
async function loadAccess() {
  const session = getSession();
  if (!session || !document.getElementById("access-status")) return;
  try {
    access = await api("GET", "/me/app-access", null, session.token);
  } catch {
    return; // не страшно: проверим при нажатии «Скачать»
  }
  showAccessStatus();
}

function showAccessStatus() {
  const status = document.getElementById("access-status");
  if (!status || !access) return;
  let text = "";
  if (access.enabled && access.waiting && !access.can_download) {
    text = t("Ждём, когда команда подтвердит ваш перевод");
  } else if (access.enabled && access.paid_until && access.waiting) {
    text = t("Оплачено до {date} · команда проверяет перевод", { date: formatDate(access.paid_until) });
  } else if (access.enabled && access.paid_until) {
    text = t("Оплачено до {date}", { date: formatDate(access.paid_until) });
  }
  status.textContent = text;
  status.hidden = !text;
  // Продлить можно заранее: новый месяц начнётся, когда кончится оплаченный
  document.getElementById("renew").hidden = !(access.enabled && access.paid_until && !access.waiting);
}

// «Скачать APK»: можно скачивать — скачиваем, иначе показываем, как оплатить.
// renew = true — «Продлить на месяц»: сразу к оплате, даже если ещё оплачено
async function startDownload(renew = false) {
  if (pricing && !pricing.enabled) {
    if (dialog.open) dialog.close();
    downloadApk(); // приложение бесплатное
    return;
  }
  const session = getSession();
  if (!session) {
    afterLogin = "download";
    openLogin();
    return;
  }
  afterLogin = null;
  showStep("checking");
  if (!dialog.open) dialog.showModal();
  try {
    access = await api("GET", "/me/app-access", null, session.token);
  } catch (e) {
    if (e.status === 401) {
      // Ключ входа больше не действует — входим заново, потом продолжим
      writeStorage(SESSION_KEY, null);
      showSignedIn();
      afterLogin = "download";
      openLogin();
    } else {
      showError(e.message, () => startDownload(renew));
    }
    return;
  }
  showAccessStatus();
  if (access.can_download && !renew) {
    dialog.close();
    downloadApk();
    return;
  }
  // Перевод уже отмечен, но команда его ещё не подтвердила — второй отмечать не нужно
  if (access.waiting) {
    showStep("pay-waiting");
    return;
  }
  showPayment();
}

// Скачать APK с GitHub (ссылка на последний выпуск)
function downloadApk() {
  track("download_apk");
  location.href = APK_URL;
}

// Шаг «Переведите … по номеру …»
function showPayment() {
  track("begin_checkout", { currency: "KZT", value: access.price });
  const price = formatTenge(access.price);
  document.getElementById("pay-text").textContent = access.paid_until
    ? t("Продлите приложение ещё на месяц: переведите {price} по номеру телефона — в Kaspi или любом банке:", { price })
    : t("Приложение стоит {price} в месяц. Переведите {price} по номеру телефона — в Kaspi или любом банке:", { price });
  document.getElementById("pay-phone").textContent = formatPhone(access.kaspi_phone);
  const name = document.getElementById("pay-name");
  name.textContent = t("Получатель: {name}", { name: access.kaspi_name || "" });
  name.hidden = !access.kaspi_name;
  document.getElementById("pay-copy").textContent = t("Скопировать номер");
  showFormError("pay-error", null);
  showStep("pay");
}

for (const button of document.querySelectorAll("[data-download]")) {
  button.addEventListener("click", () => startDownload());
}

if (document.getElementById("pay-sent")) {
  document.getElementById("renew").addEventListener("click", () => startDownload(true));

  const copyButton = document.getElementById("pay-copy");
  copyButton.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(access.kaspi_phone);
      copyButton.textContent = t("Номер скопирован");
    } catch {
      // браузер не дал копировать — номер виден на экране, его можно набрать
    }
  });

  const sentButton = document.getElementById("pay-sent");
  sentButton.addEventListener("click", () =>
    whileBusy(sentButton, async () => {
      try {
        access = await api("POST", "/me/app-access/sent", null, getSession()?.token);
      } catch (e) {
        showFormError("pay-error", e.message);
        return;
      }
      showAccessStatus();
      // Заказ для отчёта «Покупки» в Google Analytics: номер — аккаунт и срок оплаты
      track("purchase", {
        currency: "KZT",
        value: access.price,
        transaction_id: `${getSession()?.user.id}-${access.paid_until}`,
        items: [{ item_name: "SubShare для Android, 1 месяц", price: access.price, quantity: 1 }],
      });
      // Скачать можно будет, когда команда подтвердит перевод на admin.html
      showStep("pay-waiting");
    })
  );

  languageListeners.push(showAccessStatus);
  loadPricing();
  loadAccess();
}

// ---------- Отзыв ----------
// Оценка 1–5 и текст → POST /feedback. Вход не нужен; если человек вошёл, отзыв подписан его именем.
// Команде о новом отзыве пишет бот, а все отзывы видны на странице статистики.

const feedbackForm = document.getElementById("feedback-form");
feedbackForm?.addEventListener("submit", (event) => {
  event.preventDefault();
  const form = new FormData(feedbackForm);
  const stars = Number(form.get("stars"));
  if (!stars) {
    showFormError("feedback-error", t("Поставьте оценку от 1 до 5"));
    return;
  }
  showFormError("feedback-error", null);
  whileBusy(event.submitter || feedbackForm.querySelector("[type=submit]"), async () => {
    const body = { stars, text: form.get("text").trim(), contact: form.get("contact").trim(), source: "site" };
    try {
      await api("POST", "/feedback", body, getSession()?.token);
    } catch (e) {
      showFormError("feedback-error", e.message);
      return;
    }
    track("feedback_sent", { stars });
    feedbackForm.hidden = true;
    document.getElementById("feedback-done").hidden = false;
  });
});

setLanguage(language);
showSignedIn();
