// Личный чат: переписка с человеком из «Поиска людей». Пока экран открыт, новые сообщения
// подгружаются сами — как в чате группы (app/group/[id]/chat.js). Владелец группы может
// прислать приглашение: у собеседника появится карточка «Вступить в группу».
// В меню (⋮ в шапке) — пригласить в группу, заблокировать или пожаловаться.
// Долгое нажатие на сообщение — меню: ответить, закрепить (любой из двоих), своё — изменить
// или удалить, своё приглашение — отозвать.
import { Ionicons } from "@expo/vector-icons";
import { router, Stack, useFocusEffect, useLocalSearchParams } from "expo-router";
import { useCallback, useRef, useState } from "react";
import {
  ActivityIndicator,
  AppState,
  FlatList,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { Button } from "../../components/Button";
import {
  ChatInput,
  chatRows,
  DayLabel,
  messageTime,
  PinnedBar,
  ReplyQuote,
  useJumpToMessage,
} from "../../components/Chat";
import { Rating } from "../../components/Rating";
import { ServiceIcon } from "../../components/ServiceIcon";
import { EmptyState, ErrorView, Loading } from "../../components/States";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { useDialogs } from "../../lib/dialogs";
import { formatMoney, formatTime } from "../../lib/format";
import { t } from "../../lib/i18n";
import { groupsWithPlaces, inviteToMyGroup, sendReport } from "../../lib/people";
import { colors, fonts, radius, shadow } from "../../lib/theme";
import { useLoad } from "../../lib/useLoad";

const REFRESH_MS = 4000; // как часто спрашивать сервер о новых сообщениях

export default function DirectChatScreen() {
  const { userId } = useLocalSearchParams();
  const otherId = Number(userId);
  const { user } = useAuth();
  const dialogs = useDialogs();
  const { confirm, choose, toast } = dialogs;
  const insets = useSafeAreaInsets();
  // Мои группы — чтобы знать, есть ли куда пригласить собеседника
  const { data: myGroups } = useLoad(() => api.getMyGroups(), [user?.id]);

  const [chat, setChat] = useState(null); // собеседник и блокировка — из последнего ответа сервера
  const [messages, setMessages] = useState([]); // от старых к новым
  const [error, setError] = useState(null);
  const [loadingOlder, setLoadingOlder] = useState(false);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [editing, setEditing] = useState(null); // своё сообщение, которое сейчас меняют (или null)
  const [replyTo, setReplyTo] = useState(null); // сообщение, на которое отвечают (или null)
  // Прокрутка к сообщению из цитаты или закреплённого (components/Chat.js)
  const { listRef, highlight, jumpTo, onScrollToIndexFailed } = useJumpToMessage();
  const sendingNow = useRef(false); // двойное нажатие не отправит сообщение дважды
  const olderNow = useRef(false); // более ранние сообщения уже загружаются
  const reachedStart = useRef(false); // на экране уже самое первое сообщение
  // Ответы сервера могут прийти не по порядку: ответы на запросы с номером меньше
  // freshFrom уже устарели — их не показываем (как в чате группы)
  const lastRequest = useRef(0);
  const freshFrom = useRef(0);

  async function refresh() {
    const requestId = ++lastRequest.current;
    try {
      const page = await api.getChat(otherId);
      if (requestId < freshFrom.current) return;
      freshFrom.current = requestId;
      setChat(page);
      setMessages((current) => {
        if (!page.has_more) return page.messages; // пришла вся переписка
        // Более ранние сообщения, загруженные прокруткой вверх, оставляем
        const oldest = page.messages[0].id;
        return [...current.filter((m) => m.id < oldest), ...page.messages];
      });
      if (!page.has_more) reachedStart.current = true;
      setError(null);
    } catch (e) {
      if (requestId >= freshFrom.current) setError(e);
    }
  }

  // Что-то поменяли (написали, пригласили, заблокировали): ответы на запросы,
  // отправленные раньше, — ещё без этого, их не показываем
  async function refreshNow() {
    freshFrom.current = lastRequest.current + 1;
    await refresh();
  }

  // Пока экран открыт — спрашиваем сервер о новых сообщениях
  useFocusEffect(
    useCallback(() => {
      let active = true;
      let timer = null;
      async function tick() {
        if (AppState.currentState !== "background") await refresh();
        if (active) timer = setTimeout(tick, REFRESH_MS);
      }
      tick();
      return () => {
        active = false;
        clearTimeout(timer);
      };
    }, [otherId])
  );

  // Долистали до самого старого сообщения на экране — подгружаем более ранние
  async function loadOlder() {
    if (reachedStart.current || olderNow.current || messages.length === 0) return;
    olderNow.current = true;
    setLoadingOlder(true);
    try {
      const page = await api.getChat(otherId, messages[0].id);
      setMessages((current) => {
        const known = new Set(current.map((m) => m.id));
        const older = page.messages.filter((m) => !known.has(m.id));
        return [...older, ...current].sort((a, b) => a.id - b.id);
      });
      if (!page.has_more) reachedStart.current = true;
    } catch (e) {
      toast(e.message);
    } finally {
      olderNow.current = false;
      setLoadingOlder(false);
    }
  }

  async function send() {
    const clean = text.trim();
    if (!clean || sendingNow.current) return;
    if (editing) return saveEdit(clean);
    sendingNow.current = true;
    setSending(true);
    const answering = replyTo;
    setText(""); // поле и полоску «Ответ» очищаем сразу, как в мессенджерах
    setReplyTo(null);
    try {
      await api.sendDirect(otherId, clean, answering?.id);
      await refreshNow();
    } catch (e) {
      setText((current) => current || clean); // не отправилось — возвращаем текст в поле
      // …и полоску «Ответ», если только исходное сообщение не удалили (404)
      if (e.status !== 404) setReplyTo((current) => current || answering);
      toast(e.message);
    } finally {
      sendingNow.current = false;
      setSending(false);
    }
  }

  // Начать менять своё сообщение: его текст переходит в поле ввода
  function startEdit(message) {
    setReplyTo(null);
    setEditing(message);
    setText(message.text);
  }

  function cancelEdit() {
    setEditing(null);
    setText("");
  }

  // Ответить: над полем ввода появится полоска с началом сообщения
  function startReply(message) {
    if (editing) cancelEdit();
    setReplyTo(message);
  }

  // Крестик над полем ввода: передумали менять сообщение или отвечать
  function cancelInput() {
    if (editing) cancelEdit();
    setReplyTo(null);
  }

  // Сохранить новый текст. Пока сервер не ответил, текст остаётся в поле
  async function saveEdit(clean) {
    if (clean === editing.text) return cancelEdit(); // ничего не поменяли
    sendingNow.current = true;
    setSending(true);
    try {
      const saved = await api.editDirect(editing.id, clean);
      // Ответы на запросы, отправленные раньше, — ещё со старым текстом
      freshFrom.current = lastRequest.current + 1;
      setMessages((current) => current.map((m) => (m.id === saved.id ? saved : m)));
      cancelEdit();
    } catch (e) {
      toast(e.message);
      // Сообщение уже удалили или писать теперь нельзя (блокировка)
      if (e.status === 404 || e.status === 403) cancelEdit();
    } finally {
      sendingNow.current = false;
      setSending(false);
    }
  }

  // Удалить своё сообщение — у обоих. Удалённое приглашение перестаёт действовать
  async function removeMessage(message) {
    const invite = Boolean(message.invite_group_id);
    const ok = await confirm({
      title: invite ? t("Отозвать приглашение?") : t("Удалить сообщение?"),
      message: invite
        ? t("Карточка пропадёт из переписки, и вступить по ней будет нельзя.")
        : t("Оно пропадёт и у собеседника."),
      confirmText: invite ? t("Отозвать") : t("Удалить"),
      danger: true,
    });
    if (!ok) return;
    try {
      await api.deleteDirect(message.id);
      // Ответы на запросы, отправленные раньше, — ещё с этим сообщением
      freshFrom.current = lastRequest.current + 1;
      setMessages((current) => current.filter((m) => m.id !== message.id));
      if (chat.pinned?.id === message.id) setChat((current) => ({ ...current, pinned: null }));
      if (editing?.id === message.id) cancelEdit();
      if (replyTo?.id === message.id) setReplyTo(null);
      toast(invite ? t("Приглашение отозвано") : t("Сообщение удалено"));
    } catch (e) {
      toast(e.message);
    }
  }

  // Что можно сделать с сообщением (меню по долгому нажатию). При блокировке нельзя
  // отвечать, менять и закреплять — остаются «Открепить» и «Удалить»
  function messageMenu(message) {
    const invite = Boolean(message.invite_group_id);
    const options = [];
    if (chat.can_write) options.push({ value: "reply", label: t("Ответить"), icon: "arrow-undo-outline" });
    if (message.from_me && !invite && chat.can_write) {
      options.push({ value: "edit", label: t("Изменить"), icon: "create-outline" });
    }
    if (chat.pinned?.id === message.id) {
      options.push({ value: "unpin", label: t("Открепить"), icon: "pin-outline" });
    } else if (chat.can_write) {
      options.push({ value: "pin", label: t("Закрепить"), icon: "pin-outline" });
    }
    if (message.from_me) {
      // Приглашение не меняется — его можно только отозвать
      options.push(
        invite
          ? { value: "delete", label: t("Отозвать"), icon: "close-circle-outline", danger: true }
          : { value: "delete", label: t("Удалить"), icon: "trash-outline", danger: true }
      );
    }
    return options;
  }

  async function openMessageMenu(message) {
    const action = await choose({ options: messageMenu(message) });
    if (action === "reply") startReply(message);
    if (action === "edit") startEdit(message);
    if (action === "pin") pin(message);
    if (action === "unpin") unpin(message);
    if (action === "delete") removeMessage(message);
  }

  // Закрепить может любой из двоих — закреплённое увидят оба. Прежнее открепится само
  async function pin(message) {
    try {
      await api.pinDirect(message.id);
      await refreshNow();
      toast(t("Сообщение закреплено"));
    } catch (e) {
      toast(e.message);
    }
  }

  async function unpin(message) {
    try {
      await api.unpinDirect(message.id);
      await refreshNow();
      toast(t("Сообщение откреплено"));
    } catch (e) {
      toast(e.message);
    }
  }

  // «Вступить в группу» на карточке приглашения
  async function join(message) {
    try {
      const group = await api.joinFromChat(message.id);
      toast(t("Вы вступили в группу «{name}»", { name: group.name }));
      router.push(`/group/${group.id}`);
    } catch (e) {
      toast(e.message);
      refreshNow();
    }
  }

  async function block() {
    const ok = await confirm({
      title: t("Заблокировать?"),
      message: t(
        "{name} не сможет вам писать, и вы перестанете видеть анкеты друг друга. Разблокировать можно здесь же.",
        { name: chat.user.name }
      ),
      confirmText: t("Заблокировать"),
      danger: true,
    });
    if (!ok) return;
    try {
      await api.blockUser(otherId);
      cancelInput(); // писать, отвечать и менять сообщения теперь нельзя
      toast(t("Человек заблокирован"));
      await refreshNow();
    } catch (e) {
      toast(e.message);
    }
  }

  async function unblock() {
    try {
      await api.unblockUser(otherId);
      toast(t("Человек разблокирован"));
      await refreshNow();
    } catch (e) {
      toast(e.message);
    }
  }

  // Мои группы, куда можно пригласить: я владелец и есть свободные места
  const openGroups = user ? groupsWithPlaces(myGroups || [], user.id) : [];

  // Меню в шапке: пригласить в группу, заблокировать (разблокировать), пожаловаться
  async function openMenu() {
    const options = [];
    if (chat.can_write && openGroups.length > 0) {
      options.push({ value: "invite", label: t("Пригласить в группу"), icon: "person-add-outline" });
    }
    options.push(
      chat.blocked_by_me
        ? { value: "unblock", label: t("Разблокировать"), icon: "lock-open-outline" }
        : { value: "block", label: t("Заблокировать"), icon: "ban-outline", danger: true }
    );
    options.push({ value: "report", label: t("Пожаловаться"), icon: "flag-outline", danger: true });
    const action = await choose({ options });
    if (action === "invite" && (await inviteToMyGroup(dialogs, chat.user, openGroups))) await refreshNow();
    if (action === "block") await block();
    if (action === "unblock") await unblock();
    if (action === "report") await sendReport(dialogs, otherId);
  }

  if (!chat && !error) return <Loading />;
  if (!chat) {
    // Человека нет (удалил аккаунт) или написать ему нельзя — сервер ответил «не найдено»
    if (error.status === 404) return <NotFound />;
    return <ErrorView message={error.message} onRetry={refresh} />;
  }

  // Строки списка: сообщения и даты над ними (components/Chat.js)
  const rows = chatRows(messages, (a, b) => a.from_me === b.from_me);

  function renderRow({ item }) {
    if (item.day) return <DayLabel date={item.day} />;
    const { message } = item;
    // Меню по долгому нажатию — если в нём что-то есть (при блокировке у чужого сообщения пусто)
    const onLongPress = messageMenu(message).length > 0 ? () => openMessageMenu(message) : null;
    const highlighted = highlight === message.id;
    if (message.invite_group_id) {
      return (
        <InviteCard
          message={message}
          name={chat.user.name}
          highlighted={highlighted}
          onJoin={() => join(message)}
          onLongPress={onLongPress}
        />
      );
    }
    return (
      <MessageBubble
        message={message}
        myId={user?.id}
        continued={item.continued}
        editing={editing?.id === message.id}
        highlighted={highlighted}
        onLongPress={onLongPress}
        onQuotePress={() => jumpTo(rows, message.reply_to_id)}
      />
    );
  }

  // Над экраном — панель заголовка: клавиатуре нужно знать её высоту (как в components/Screen.js)
  const headerHeight = insets.top + (Platform.OS === "ios" ? 44 : 56);

  return (
    <KeyboardAvoidingView style={styles.screen} behavior="padding" keyboardVerticalOffset={headerHeight}>
      <Stack.Screen
        options={{
          title: chat.user.name,
          headerTitle: () => <ChatTitle person={chat.user} />,
          headerRight: () => (
            <Pressable
              onPress={openMenu}
              hitSlop={10}
              accessibilityRole="button"
              accessibilityLabel={t("Ещё")}
              style={({ pressed }) => [styles.menuButton, pressed && styles.pressed]}
            >
              <Ionicons name="ellipsis-vertical" size={20} color={colors.text} />
            </Pressable>
          ),
        }}
      />

      {/* Закреплённое сообщение: нажатие — прокрутить к нему, крестик — открепить (у обоих) */}
      {chat.pinned ? (
        <PinnedBar
          message={chat.pinned}
          onPress={() => jumpTo(rows, chat.pinned.id)}
          onUnpin={() => unpin(chat.pinned)}
        />
      ) : null}

      {/* Сообщения уже есть, но обновить их не получилось (например, пропала сеть) */}
      {error ? (
        <View style={styles.reloadError}>
          <Ionicons name="cloud-offline-outline" size={18} color={colors.overdue} />
          <Text style={styles.reloadErrorText}>
            {t("Не получилось обновить.")} {error.message}
          </Text>
        </View>
      ) : null}

      {messages.length === 0 ? (
        <View style={styles.empty}>
          <EmptyState
            icon="chatbubbles-outline"
            title={t("Сообщений пока нет")}
            text={t("Поздоровайтесь и расскажите, какую подписку хотите разделить.")}
          />
        </View>
      ) : (
        <FlatList
          ref={listRef}
          data={rows}
          inverted
          onScrollToIndexFailed={onScrollToIndexFailed}
          keyExtractor={(row) => row.key}
          renderItem={renderRow}
          contentContainerStyle={styles.list}
          onEndReached={loadOlder}
          onEndReachedThreshold={0.3}
          ListFooterComponent={
            loadingOlder ? <ActivityIndicator color={colors.sapphire} style={styles.olderLoading} /> : null
          }
          keyboardShouldPersistTaps="handled"
        />
      )}

      {chat.can_write ? (
        <ChatInput
          value={text}
          onChange={setText}
          onSend={send}
          sending={sending}
          editing={editing}
          replyTo={replyTo}
          replyName={replyTo && !replyTo.from_me ? chat.user.name : null}
          onCancel={cancelInput}
        />
      ) : (
        <View style={[styles.blocked, { paddingBottom: Math.max(insets.bottom, 12) }]}>
          <Text style={styles.blockedText}>
            {chat.blocked_by_me
              ? t("Вы заблокировали этого человека.")
              : t("Этот человек не принимает от вас сообщения.")}
          </Text>
          {chat.blocked_by_me ? (
            <Button title={t("Разблокировать")} variant="secondary" small onPress={unblock} />
          ) : null}
        </View>
      )}
    </KeyboardAvoidingView>
  );
}

// Заголовок: имя собеседника и его рейтинг (имя — шрифтом Onest: в Unbounded нет казахских букв)
function ChatTitle({ person }) {
  return (
    <View style={styles.title}>
      <Text style={styles.titleName} numberOfLines={1}>
        {person.name}
      </Text>
      <Rating rating={person.rating} count={person.ratings_count} />
    </View>
  );
}

// Сообщение: свои — справа и синие, собеседника — слева.
// editing — это сообщение сейчас меняют: оно бледнее остальных; highlighted — к нему только что
// прокрутили. У ответа сверху цитата: нажатие на неё — onQuotePress
function MessageBubble({ message, myId, continued, editing, highlighted, onLongPress, onQuotePress }) {
  const mine = message.from_me;
  return (
    <View
      style={[styles.row, mine && styles.rowMine, !continued && styles.rowFirst, highlighted && styles.rowHighlighted]}
    >
      <Pressable
        onLongPress={onLongPress}
        disabled={!onLongPress}
        delayLongPress={350}
        style={[styles.bubble, mine ? styles.bubbleMine : styles.bubbleOther, editing && styles.bubbleEditing]}
      >
        {message.reply_to_id ? <ReplyQuote message={message} myId={myId} mine={mine} onPress={onQuotePress} /> : null}
        <Text style={[styles.text, mine && styles.textMine]}>{message.text}</Text>
        <Text style={[styles.time, mine && styles.timeMine]}>{messageTime(message)}</Text>
      </Pressable>
    </View>
  );
}

// Приглашение в группу. Приглашённому — кнопка «Вступить в группу», пригласившему — что
// вступить можно одним нажатием. Группу удалили — приглашение больше не действует.
// Долгое нажатие (onLongPress) — меню: ответить, закрепить, своё приглашение — отозвать
function InviteCard({ message, name, highlighted, onJoin, onLongPress }) {
  const mine = message.from_me;
  const invitation = message.invitation;
  const full = invitation && invitation.members_count >= invitation.max_members;
  let footer = null;
  if (message.joined) {
    footer = <Text style={styles.joined}>✓ {mine ? t("{name} уже в группе", { name }) : t("Вы уже в группе")}</Text>;
  } else if (full) {
    footer = <Text style={styles.inviteHint}>{t("Мест в группе уже нет.")}</Text>;
  } else if (mine) {
    footer = <Text style={styles.inviteHint}>{t("{name} сможет вступить одним нажатием.", { name })}</Text>;
  } else {
    footer = <Button title={t("Вступить в группу")} icon="enter-outline" small onPress={onJoin} />;
  }
  // Карточка нажимается (долго), только если в меню что-то есть
  const Box = onLongPress ? Pressable : View;
  const pressProps = onLongPress ? { onLongPress, delayLongPress: 350 } : {};
  return (
    <View style={[styles.row, mine && styles.rowMine, styles.rowFirst, highlighted && styles.rowHighlighted]}>
      <Box {...pressProps} style={styles.invite}>
        {invitation ? (
          <>
            <View style={styles.inviteHead}>
              <ServiceIcon serviceName={invitation.service_name} size={40} />
              <View style={styles.inviteTitle}>
                <Text style={styles.inviteLabel}>
                  {mine ? t("Вы пригласили в группу") : t("Приглашение в группу")}
                </Text>
                <Text style={styles.inviteGroup} numberOfLines={2}>
                  {invitation.group_name}
                </Text>
              </View>
            </View>
            <Text style={styles.inviteLine}>
              {t("Доля новичка: {amount} в месяц", { amount: formatMoney(invitation.share) })}
              {" · "}
              {t("{count} из {max} участников", {
                count: invitation.members_count,
                max: invitation.max_members,
              })}
            </Text>
            {footer}
          </>
        ) : (
          <Text style={styles.inviteHint}>{t("Приглашение больше не действует: группу удалили.")}</Text>
        )}
        <Text style={styles.inviteTime}>{formatTime(message.created_at)}</Text>
      </Box>
    </View>
  );
}

// Переписки нет: человек удалил аккаунт (или анкету, а написать ему вы ещё не успели)
function NotFound() {
  return (
    <View style={styles.notFound}>
      <EmptyState
        icon="person-outline"
        title={t("Чат не найден")}
        text={t("Возможно, человек удалил аккаунт или свою анкету.")}
        action={
          <Button
            title={t("Назад")}
            icon="arrow-back"
            small
            onPress={() => (router.canGoBack() ? router.back() : router.replace("/chats"))}
          />
        }
      />
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.cloud },
  list: { paddingHorizontal: 12, paddingVertical: 12 },
  olderLoading: { marginVertical: 12 },
  empty: { flex: 1, justifyContent: "center", padding: 20 },
  notFound: { flex: 1, justifyContent: "center", padding: 20, backgroundColor: colors.cloud },
  pressed: { opacity: 0.75 },

  title: { maxWidth: 240 },
  titleName: { fontFamily: fonts.semibold, fontSize: 16.5, color: colors.text },
  menuButton: { paddingHorizontal: 6, paddingVertical: 4 },

  reloadError: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    margin: 12,
    marginBottom: 0,
    padding: 12,
    borderRadius: radius.m,
    backgroundColor: "rgba(255, 107, 107, 0.12)",
  },
  reloadErrorText: { flex: 1, fontFamily: fonts.regular, fontSize: 13.5, lineHeight: 19, color: colors.text },

  // Сообщения
  row: { flexDirection: "row", marginTop: 3 },
  rowFirst: { marginTop: 10 },
  rowMine: { justifyContent: "flex-end" },
  // Сообщение, к которому прокрутили: полоса во всю ширину экрана
  rowHighlighted: { marginHorizontal: -12, paddingHorizontal: 12, backgroundColor: "rgba(73, 157, 252, 0.18)" },
  bubble: { maxWidth: "80%", paddingTop: 8, paddingBottom: 6, paddingHorizontal: 12, borderRadius: 18 },
  bubbleMine: { backgroundColor: colors.sapphire, borderBottomRightRadius: 6 },
  bubbleOther: { backgroundColor: colors.white, borderBottomLeftRadius: 6, ...shadow },
  bubbleEditing: { opacity: 0.55 },
  text: { fontFamily: fonts.regular, fontSize: 15.5, lineHeight: 21, color: colors.text },
  textMine: { color: colors.white },
  time: { alignSelf: "flex-end", marginTop: 2, fontFamily: fonts.regular, fontSize: 11.5, color: colors.textMuted },
  timeMine: { color: colors.lavender },

  // Приглашение в группу
  invite: {
    width: "85%",
    maxWidth: 360,
    gap: 10,
    padding: 14,
    borderRadius: 18,
    borderWidth: 1.5,
    borderColor: colors.lavender,
    backgroundColor: colors.white,
    ...shadow,
  },
  inviteHead: { flexDirection: "row", alignItems: "center", gap: 12 },
  inviteTitle: { flex: 1, gap: 2 },
  inviteLabel: { fontFamily: fonts.medium, fontSize: 13, color: colors.textMuted },
  inviteGroup: { fontFamily: fonts.semibold, fontSize: 16, color: colors.text },
  inviteLine: { fontFamily: fonts.regular, fontSize: 14, lineHeight: 20, color: colors.text },
  inviteHint: { fontFamily: fonts.regular, fontSize: 13.5, lineHeight: 19, color: colors.textMuted },
  joined: { fontFamily: fonts.semibold, fontSize: 14, color: "#16866F" },
  inviteTime: { alignSelf: "flex-end", fontFamily: fonts.regular, fontSize: 11.5, color: colors.textMuted },

  // Писать нельзя: блокировка
  blocked: {
    alignItems: "center",
    gap: 10,
    paddingTop: 12,
    paddingHorizontal: 16,
    borderTopWidth: 1,
    borderTopColor: colors.border,
    backgroundColor: colors.white,
  },
  blockedText: { fontFamily: fonts.regular, fontSize: 14, color: colors.textMuted, textAlign: "center" },
});
