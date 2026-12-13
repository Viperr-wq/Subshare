// Все обращения к серверу SubShare (бэкенд на FastAPI) собраны здесь.
// Экраны не пишут fetch сами, а вызывают готовые функции: api.getGroup(5) и т.д.
// Список эндпоинтов сервера — на странице <адрес сервера>/docs.
import { getLanguage, t } from "./i18n";

// Адрес сервера задаётся переменной окружения EXPO_PUBLIC_API_URL при сборке
// (на Render — в render.yaml, для APK — в eas.json, на своём компьютере — в файле
// mobile/.env, образец — mobile/.env.example). Если её нет — работаем с сервером на Render.
export const API_URL = (process.env.EXPO_PUBLIC_API_URL || "https://subshare-kz-api.onrender.com").replace(
  /\/+$/,
  ""
);

// Ошибка от сервера: текст для человека + HTTP-код (например, 404 — «не найдено»)
export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

// Ключ входа (токен) того, кто вошёл. Его задаёт lib/auth.js после входа,
// а request() прикладывает к каждому запросу: заголовок «Authorization: Bearer <ключ>».
let authToken = null;
// Что делать, если сервер ответил «ключ недействителен» (401). Тоже задаёт lib/auth.js
let onUnauthorized = () => {};

export function setAuthToken(token) {
  authToken = token;
}

export function setOnUnauthorized(handler) {
  onUnauthorized = handler;
}

async function request(method, path, body) {
  const token = authToken; // с каким ключом ушёл запрос
  const headers = { "Accept-Language": getLanguage() }; // на этом языке сервер пишет ошибки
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
    throw new ApiError(t("Нет связи с сервером. Проверьте интернет и попробуйте ещё раз."), 0);
  }

  // Ключ больше не действует (например, базу на сервере очистили) — просим войти заново.
  // Сверяем с текущим ключом: ответ мог прийти, когда человек уже вошёл по-новому
  if (response.status === 401 && token && token === authToken) onUnauthorized();

  if (response.status === 204) return null; // «успешно, ответа нет» (например, после удаления)

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    // Сервер присылает понятный текст ошибки (на языке приложения) в поле detail
    let message = t("Ошибка сервера ({status}). Попробуйте ещё раз.", { status: response.status });
    if (typeof data?.detail === "string") message = data.detail;
    else if (response.status === 422) message = t("Проверьте введённые данные");
    throw new ApiError(message, response.status);
  }
  return data;
}

export const api = {
  // Вход через Telegram: telegramStart → { code, url }, потом telegramCheck(code, pin)
  // с кодом из бота → { token, user }. login (по паролю) — только для демо.
  telegramStart: () => request("POST", "/login/telegram"),
  telegramCheck: (code, pin) => request("POST", "/login/telegram/check", { code, pin }),
  login: (phone, password) => request("POST", "/login", { phone, password }),
  // По почте: registerEmail({ name, email, phone, password }) → письмо с кодом → confirmEmail.
  // Забыли пароль: forgotPassword(email) → письмо с кодом → resetPassword. Все возвращают { token, user }
  registerEmail: (data) => request("POST", "/register/email", data),
  confirmEmail: (email, code) => request("POST", "/register/email/confirm", { email, code }),
  loginEmail: (email, password) => request("POST", "/login/email", { email, password }),
  forgotPassword: (email) => request("POST", "/password/forgot", { email }),
  resetPassword: (email, code, password) =>
    request("POST", "/password/reset", { email, code, password }),
  logout: () => request("POST", "/logout"),

  // Профиль
  getMe: () => request("GET", "/me"),
  updateMe: (changes) => request("PATCH", "/me", changes), // { name } или { language }
  deleteMe: () => request("DELETE", "/me"),
  getMyGroups: () => request("GET", "/me/groups"),
  getMyDebts: () => request("GET", "/me/debts"),
  getMyRating: () => request("GET", "/me/rating"), // { rating, ratings_count }

  // Группы
  createGroup: (data) => request("POST", "/groups", data),
  getGroup: (groupId) => request("GET", `/groups/${groupId}`),
  updateGroup: (groupId, changes) => request("PATCH", `/groups/${groupId}`, changes),
  deleteGroup: (groupId) => request("DELETE", `/groups/${groupId}`),
  inviteMember: (groupId, name, phone) =>
    request("POST", `/groups/${groupId}/invite`, { name, phone }),
  removeMember: (groupId, userId) => request("DELETE", `/groups/${groupId}/members/${userId}`),
  // Ссылка-приглашение { code, url }: владелец отправляет её в общий чат.
  // reset = true — новая ссылка, старая перестаёт работать
  getInviteLink: (groupId, reset = false) =>
    request("POST", `/groups/${groupId}/invite-link${reset ? "?reset=true" : ""}`),
  getInvitation: (code) => request("GET", `/join/${encodeURIComponent(code)}`), // работает и без входа
  joinGroup: (code) => request("POST", `/join/${encodeURIComponent(code)}`), // → группа
  // Оценка участника: от 1 до 5 звёзд. Сервер вернёт группу с новыми средними оценками
  rateMember: (groupId, userId, stars) =>
    request("PUT", `/groups/${groupId}/members/${userId}/rating`, { stars }),

  // Чат группы. getMessages → { messages, has_more }: последние сообщения, а с before
  // (id самого старого из полученных) — более ранние
  getMessages: (groupId, before) =>
    request("GET", `/groups/${groupId}/messages${before ? `?before=${before}` : ""}`),
  // replyToId — ответ на это сообщение (над ответом будет цитата)
  sendMessage: (groupId, text, replyToId = null) =>
    request("POST", `/groups/${groupId}/messages`, { text, reply_to_id: replyToId }),
  deleteMessage: (groupId, messageId) =>
    request("DELETE", `/groups/${groupId}/messages/${messageId}`),
  // Изменить своё сообщение — ответ: сообщение с новым текстом и edited: true
  editMessage: (groupId, messageId, text) =>
    request("PATCH", `/groups/${groupId}/messages/${messageId}`, { text }),
  // Закрепить (только владелец группы). Закреплённое — pinned в ответе getMessages
  pinMessage: (groupId, messageId) => request("POST", `/groups/${groupId}/messages/${messageId}/pin`),
  unpinMessage: (groupId, messageId) => request("DELETE", `/groups/${groupId}/messages/${messageId}/pin`),

  // Поиск людей: анкеты (свои — с mine: true). createListing({ kind: "offer", group_id, text })
  // — «есть группа, ищу участников», createListing({ kind: "seek", service_name, text }) — «ищу группу»
  getListings: () => request("GET", "/listings"),
  createListing: (data) => request("POST", "/listings", data),
  // Изменить свою анкету: { text } или, у анкеты «ищу группу», ещё и { service_name }
  updateListing: (listingId, data) => request("PATCH", `/listings/${listingId}`, data),
  deleteListing: (listingId) => request("DELETE", `/listings/${listingId}`),
  blockUser: (userId) => request("POST", `/users/${userId}/block`),
  unblockUser: (userId) => request("DELETE", `/users/${userId}/block`),
  // Жалоба: reason — "fraud", "spam", "rude" или "other"; listingId — если жалуются на анкету
  report: (userId, reason, listingId = null) =>
    request("POST", "/reports", { user_id: userId, listing_id: listingId, reason }),

  // Личные чаты. getChat → { user, messages, has_more, blocked_by_me, can_write },
  // с before — более ранние сообщения, как в чате группы
  getChats: () => request("GET", "/chats"),
  getUnreadChats: () => request("GET", "/chats/unread"), // { count }
  getChat: (userId, before) => request("GET", `/chats/${userId}${before ? `?before=${before}` : ""}`),
  sendDirect: (userId, text, replyToId = null) =>
    request("POST", `/chats/${userId}/messages`, { text, reply_to_id: replyToId }),
  // Первое сообщение по номеру телефона (+7XXXXXXXXXX) → собеседник { id, name }
  sendDirectByPhone: (phone, text) => request("POST", "/chats/by-phone", { phone, text }),
  inviteToGroup: (userId, groupId) => request("POST", `/chats/${userId}/invite`, { group_id: groupId }),
  joinFromChat: (messageId) => request("POST", `/chats/messages/${messageId}/join`), // → группа
  editDirect: (messageId, text) => request("PATCH", `/chats/messages/${messageId}`, { text }),
  deleteDirect: (messageId) => request("DELETE", `/chats/messages/${messageId}`), // и приглашение — отзывает его
  // Закрепить может любой из двоих. Закреплённое — pinned в ответе getChat
  pinDirect: (messageId) => request("POST", `/chats/messages/${messageId}/pin`),
  unpinDirect: (messageId) => request("DELETE", `/chats/messages/${messageId}/pin`),

  // Платежи за месяц (period — строка «2026-10»)
  getPeriod: (groupId, period) => request("GET", `/groups/${groupId}/payments/${period}`),
  createInvoices: (groupId, period) => request("POST", `/groups/${groupId}/payments/${period}`),
  markSent: (paymentId) => request("POST", `/payments/${paymentId}/sent`), // участник: «Я перевёл»
  markPaid: (paymentId) => request("POST", `/payments/${paymentId}/pay`), // владелец: «Получил»
  markNotReceived: (paymentId) => request("POST", `/payments/${paymentId}/not-received`),
  remindPayment: (paymentId) => request("POST", `/payments/${paymentId}/remind`), // владелец: «Напомнить»

  // Отзыв о SubShare: stars — оценка 1–5, text — что понравилось и что улучшить
  sendFeedback: (stars, text) => request("POST", "/feedback", { stars, text, source: "app" }),
};
