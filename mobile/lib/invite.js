// Приглашение в группу по ссылке, пока человек входит в аккаунт.
// Экран приглашения (app/join/[code].js) запоминает код перед входом, а главный экран
// после входа возвращает человека к приглашению — там он нажмёт «Вступить в группу».
let pendingCode = null;

export function rememberInvite(code) {
  pendingCode = code;
}

// Код приглашения, с которого человек ушёл входить. Отдаётся один раз
export function takeInvite() {
  const code = pendingCode;
  pendingCode = null;
  return code;
}
