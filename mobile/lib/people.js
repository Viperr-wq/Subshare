// «Поиск людей»: действия, которые есть и на анкете (вкладка «Поиск»), и в личном чате, —
// пожаловаться на человека и пригласить его в свою группу.
//
//   const dialogs = useDialogs();
//   await sendReport(dialogs, userId, listingId);
//   const groups = groupsWithPlaces(myGroups, user.id);
//   if (await inviteToMyGroup(dialogs, { id, name }, groups)) { ... }
import { api } from "./api";
import { t } from "./i18n";

// Причины жалобы — как на сервере (ReportIn в app/schemas.py). Тексты переводятся при показе
const REASONS = [
  { value: "fraud", label: "Мошенничество" },
  { value: "spam", label: "Спам или реклама" },
  { value: "rude", label: "Грубость" },
  { value: "other", label: "Другое" },
];

// Жалоба: окно с причинами → сервер → сообщение команде SubShare.
// listingId — если жалуются на анкету, без него — на переписку
export async function sendReport({ choose, toast }, userId, listingId = null) {
  const reason = await choose({
    title: listingId ? t("Пожаловаться на анкету") : t("Пожаловаться"),
    message: t("Что случилось? Команда SubShare проверит и, если нужно, удалит анкету."),
    options: REASONS.map((r) => ({ value: r.value, label: t(r.label) })),
  });
  if (!reason) return;
  try {
    await api.report(userId, reason, listingId);
    toast(t("Жалоба отправлена — спасибо!"));
  } catch (e) {
    toast(e.message);
  }
}

// Мои группы, куда можно пригласить: я в них владелец и есть свободные места
export function groupsWithPlaces(groups, userId) {
  return groups.filter((g) => g.owner_id === userId && g.members.length < g.max_members);
}

// Приглашение в свою группу через личный чат: одна подходящая группа — спрашиваем
// «Пригласить?», несколько — в какую. person — { id, name }.
// Ответ: true — приглашение отправлено (оно появится в переписке)
export async function inviteToMyGroup({ choose, confirm, toast }, person, groups) {
  let groupId = null;
  if (groups.length === 1) {
    const ok = await confirm({
      title: t("Пригласить в группу?"),
      message: t("{name} получит приглашение в личном чате и сможет вступить в группу «{group}» одним нажатием.", {
        name: person.name,
        group: groups[0].name,
      }),
      confirmText: t("Пригласить"),
    });
    if (ok) groupId = groups[0].id;
  } else {
    groupId = await choose({
      title: t("В какую группу пригласить?"),
      message: t("{name} получит приглашение в личном чате и сможет вступить одним нажатием.", { name: person.name }),
      options: groups.map((g) => ({ value: g.id, label: g.name })),
    });
  }
  if (!groupId) return false;
  try {
    await api.inviteToGroup(person.id, groupId);
    toast(t("Приглашение отправлено"));
    return true;
  } catch (e) {
    toast(e.message);
    return false;
  }
}
