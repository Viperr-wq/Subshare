// Экран «Чат группы»: сообщения участников и поле ввода внизу.
// Пока чат открыт, новые сообщения подгружаются сами — раз в несколько секунд.
// Долгое нажатие на сообщение — меню: ответить на него, своё — изменить или удалить.
// Владелец группы может удалить и чужое сообщение, а ещё закрепить любое — оно будет вверху чата.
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

import { Avatar, avatarColor } from "../../../components/Avatar";
import { Button } from "../../../components/Button";
import {
  ChatInput,
  chatRows,
  DayLabel,
  messageTime,
  PinnedBar,
  ReplyQuote,
  useJumpToMessage,
} from "../../../components/Chat";
import { EmptyState, ErrorView, Loading } from "../../../components/States";
import { api } from "../../../lib/api";
import { useAuth } from "../../../lib/auth";
import { useDialogs } from "../../../lib/dialogs";
import { t } from "../../../lib/i18n";
import { colors, fonts, radius, shadow } from "../../../lib/theme";
import { useLoad } from "../../../lib/useLoad";

const REFRESH_MS = 4000; // как часто спрашивать сервер о новых сообщениях

export default function ChatScreen() {
  const { id } = useLocalSearchParams();
  const groupId = Number(id);
  const { user } = useAuth();
  const { confirm, choose, toast } = useDialogs();
  const insets = useSafeAreaInsets();
  // Группа нужна для заголовка и чтобы знать, кто владелец: он может удалять любые сообщения
  const { data: group } = useLoad(() => api.getGroup(groupId), [groupId]);

  const [messages, setMessages] = useState([]); // от старых к новым
  const [loaded, setLoaded] = useState(false); // сервер хотя бы раз прислал сообщения
  const [error, setError] = useState(null);
  const [loadingOlder, setLoadingOlder] = useState(false);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [editing, setEditing] = useState(null); // своё сообщение, которое сейчас меняют (или null)
  const [replyTo, setReplyTo] = useState(null); // сообщение, на которое отвечают (или null)
  const [pinned, setPinned] = useState(null); // закреплённое сообщение (или null)
  // Прокрутка к сообщению из цитаты или закреплённого (components/Chat.js)
  const { listRef, highlight, jumpTo, onScrollToIndexFailed } = useJumpToMessage();
  // Значения, которые меняются без перерисовки экрана (useRef):
  const sendingNow = useRef(false); // двойное нажатие не отправит сообщение дважды
  const olderNow = useRef(false); // более ранние сообщения уже загружаются
  const reachedStart = useRef(false); // на экране уже самое первое сообщение чата

  // Ответы сервера могут прийти не по порядку. У каждого запроса свой номер,
  // и ответы на запросы с номером меньше freshFrom уже устарели — их не показываем
  const lastRequest = useRef(0);
  const freshFrom = useRef(0);

  // Последние сообщения с сервера. Они заменяют на экране то, что было за то же время:
  // так появляются новые сообщения и пропадают удалённые
  async function refresh() {
    const requestId = ++lastRequest.current;
    try {
      const page = await api.getMessages(groupId);
      if (requestId < freshFrom.current) return;
      freshFrom.current = requestId;
      setMessages((current) => {
        if (!page.has_more) return page.messages; // пришла вся переписка
        // Более ранние сообщения, загруженные прокруткой вверх, оставляем
        const oldest = page.messages[0].id;
        return [...current.filter((m) => m.id < oldest), ...page.messages];
      });
      setPinned(page.pinned);
      if (!page.has_more) reachedStart.current = true;
      setLoaded(true);
      setError(null);
    } catch (e) {
      if (requestId >= freshFrom.current) setError(e);
    }
  }

  // Пока экран открыт — спрашиваем сервер о новых сообщениях. Следующий запрос уходит,
  // только когда пришёл ответ на прошлый, — даже при медленном интернете они не копятся
  useFocusEffect(
    useCallback(() => {
      let active = true;
      let timer = null;
      async function tick() {
        // Приложение свёрнуто (или вкладка браузера скрыта) — сервер зря не спрашиваем
        if (AppState.currentState !== "background") await refresh();
        if (active) timer = setTimeout(tick, REFRESH_MS);
      }
      tick();
      return () => {
        active = false;
        clearTimeout(timer);
      };
    }, [groupId])
  );

  // Долистали до самого старого сообщения на экране — подгружаем более ранние
  async function loadOlder() {
    if (reachedStart.current || olderNow.current || messages.length === 0) return;
    olderNow.current = true;
    setLoadingOlder(true);
    try {
      const page = await api.getMessages(groupId, messages[0].id);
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
      await api.sendMessage(groupId, clean, answering?.id);
      // Ответы на запросы, отправленные раньше, — ещё без этого сообщения
      freshFrom.current = lastRequest.current + 1;
      await refresh();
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
      const saved = await api.editMessage(groupId, editing.id, clean);
      // Ответы на запросы, отправленные раньше, — ещё со старым текстом
      freshFrom.current = lastRequest.current + 1;
      setMessages((current) => current.map((m) => (m.id === saved.id ? saved : m)));
      setPinned((current) => (current?.id === saved.id ? saved : current));
      cancelEdit();
    } catch (e) {
      toast(e.message);
      if (e.status === 404) cancelEdit(); // сообщение уже удалили
    } finally {
      sendingNow.current = false;
      setSending(false);
    }
  }

  // Долгое нажатие на сообщение. Ответить можно на любое, изменить — только своё.
  // Владелец группы закрепляет сообщения и может удалить любое
  async function openMessageMenu(message) {
    const mine = message.user_id === user?.id;
    const owner = group?.owner_id === user?.id;
    const options = [{ value: "reply", label: t("Ответить"), icon: "arrow-undo-outline" }];
    if (mine) options.push({ value: "edit", label: t("Изменить"), icon: "create-outline" });
    if (owner && pinned?.id === message.id) {
      options.push({ value: "unpin", label: t("Открепить"), icon: "pin-outline" });
    } else if (owner) {
      options.push({ value: "pin", label: t("Закрепить"), icon: "pin-outline" });
    }
    if (mine || owner) options.push({ value: "delete", label: t("Удалить"), icon: "trash-outline", danger: true });
    const action = await choose({ options });
    if (action === "reply") startReply(message);
    if (action === "edit") startEdit(message);
    if (action === "pin") pin(message);
    if (action === "unpin") unpin(message);
    if (action === "delete") removeMessage(message);
  }

  // Закрепить сообщение (только владелец). Прежнее закреплённое открепится само
  async function pin(message) {
    try {
      await api.pinMessage(groupId, message.id);
      freshFrom.current = lastRequest.current + 1; // ответы на прежние запросы — ещё без закрепа
      await refresh();
      toast(t("Сообщение закреплено"));
    } catch (e) {
      toast(e.message);
    }
  }

  async function unpin(message) {
    try {
      await api.unpinMessage(groupId, message.id);
      freshFrom.current = lastRequest.current + 1;
      await refresh();
      toast(t("Сообщение откреплено"));
    } catch (e) {
      toast(e.message);
    }
  }

  async function removeMessage(message) {
    const ok = await confirm({
      title: t("Удалить сообщение?"),
      message: t("Оно пропадёт у всех участников группы."),
      confirmText: t("Удалить"),
      danger: true,
    });
    if (!ok) return;
    try {
      await api.deleteMessage(groupId, message.id);
      // Ответы на запросы, отправленные раньше, — ещё с этим сообщением
      freshFrom.current = lastRequest.current + 1;
      setMessages((current) => current.filter((m) => m.id !== message.id));
      setPinned((current) => (current?.id === message.id ? null : current));
      if (editing?.id === message.id) cancelEdit();
      if (replyTo?.id === message.id) setReplyTo(null);
      toast(t("Сообщение удалено"));
    } catch (e) {
      toast(e.message);
    }
  }

  if (!loaded && !error) return <Loading />;
  if (!loaded) {
    // Группу удалили или вас из неё убрали — сервер ответил «не найдено»
    if (error.status === 404) return <NotFound />;
    return <ErrorView message={error.message} onRetry={refresh} />;
  }

  // Строки списка: сообщения и даты над ними (components/Chat.js). Имя и кружок —
  // только у первого из нескольких сообщений подряд от одного человека
  const rows = chatRows(messages, (a, b) => a.user_id === b.user_id);

  function renderRow({ item }) {
    if (item.day) return <DayLabel date={item.day} />;
    const { message } = item;
    return (
      <MessageBubble
        message={message}
        myId={user?.id}
        continued={item.continued}
        editing={editing?.id === message.id}
        highlighted={highlight === message.id}
        onLongPress={() => openMessageMenu(message)}
        onQuotePress={() => jumpTo(rows, message.reply_to_id)}
      />
    );
  }

  // Ответ: на чьё сообщение отвечаем (null — на своё)
  const replyName = replyTo && replyTo.user_id !== user?.id ? replyTo.user_name : null;

  // Над экраном — панель заголовка: клавиатуре нужно знать её высоту (как в components/Screen.js)
  const headerHeight = insets.top + (Platform.OS === "ios" ? 44 : 56);

  return (
    <KeyboardAvoidingView style={styles.screen} behavior="padding" keyboardVerticalOffset={headerHeight}>
      <Stack.Screen options={{ title: group?.name || t("Чат группы") }} />

      {/* Закреплённое сообщение: нажатие — прокрутить к нему, крестик (у владельца) — открепить */}
      {pinned ? (
        <PinnedBar
          message={pinned}
          onPress={() => jumpTo(rows, pinned.id)}
          onUnpin={group?.owner_id === user?.id ? () => unpin(pinned) : null}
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
            text={t("Напишите первым — сообщения увидят все участники группы.")}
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

      <ChatInput
        value={text}
        onChange={setText}
        onSend={send}
        sending={sending}
        editing={editing}
        replyTo={replyTo}
        replyName={replyName}
        onCancel={cancelInput}
      />
    </KeyboardAvoidingView>
  );
}

// Сообщение. Свои — справа и синие, чужие — слева, с именем и кружком автора.
// continued — это продолжение: прошлое сообщение того же человека, поэтому без имени и кружка.
// editing — это сообщение сейчас меняют: оно бледнее остальных; highlighted — к нему только что
// прокрутили. У ответа сверху цитата: нажатие на неё — onQuotePress
function MessageBubble({ message, myId, continued, editing, highlighted, onLongPress, onQuotePress }) {
  const mine = message.user_id === myId;
  return (
    <View
      style={[styles.row, mine && styles.rowMine, !continued && styles.rowFirst, highlighted && styles.rowHighlighted]}
    >
      {!mine ? (
        <View style={styles.avatarSlot}>
          {!continued ? <Avatar name={message.user_name} id={message.user_id} size={30} /> : null}
        </View>
      ) : null}
      <Pressable
        onLongPress={onLongPress}
        delayLongPress={350}
        style={[styles.bubble, mine ? styles.bubbleMine : styles.bubbleOther, editing && styles.bubbleEditing]}
      >
        {!mine && !continued ? (
          <Text style={[styles.author, { color: avatarColor(message.user_id) }]} numberOfLines={1}>
            {message.user_name}
          </Text>
        ) : null}
        {message.reply_to_id ? <ReplyQuote message={message} myId={myId} mine={mine} onPress={onQuotePress} /> : null}
        <Text style={[styles.text, mine && styles.textMine]}>{message.text}</Text>
        <Text style={[styles.time, mine && styles.timeMine]}>{messageTime(message)}</Text>
      </Pressable>
    </View>
  );
}

// Чата нет: группу удалили или вас из неё убрали
function NotFound() {
  return (
    <View style={styles.notFound}>
      <EmptyState
        icon="search-outline"
        title={t("Группа не найдена")}
        text={t("Возможно, её удалили. Вернитесь к списку подписок.")}
        action={
          <Button
            title={t("Назад")}
            icon="arrow-back"
            small
            onPress={() => (router.canGoBack() ? router.back() : router.replace("/"))}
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
  row: { flexDirection: "row", alignItems: "flex-end", gap: 8, marginTop: 3 },
  rowFirst: { marginTop: 10 },
  rowMine: { justifyContent: "flex-end" },
  // Сообщение, к которому прокрутили: полоса во всю ширину экрана
  rowHighlighted: { marginHorizontal: -12, paddingHorizontal: 12, backgroundColor: "rgba(73, 157, 252, 0.18)" },
  avatarSlot: { width: 30 }, // место под кружок есть и у продолжений — сообщения стоят ровно
  bubble: {
    maxWidth: "80%",
    paddingTop: 8,
    paddingBottom: 6,
    paddingHorizontal: 12,
    borderRadius: 18,
  },
  bubbleMine: { backgroundColor: colors.sapphire, borderBottomRightRadius: 6 },
  bubbleOther: { backgroundColor: colors.white, borderBottomLeftRadius: 6, ...shadow },
  bubbleEditing: { opacity: 0.55 },
  author: { fontFamily: fonts.semibold, fontSize: 13.5, marginBottom: 2 },
  text: { fontFamily: fonts.regular, fontSize: 15.5, lineHeight: 21, color: colors.text },
  textMine: { color: colors.white },
  time: { alignSelf: "flex-end", marginTop: 2, fontFamily: fonts.regular, fontSize: 11.5, color: colors.textMuted },
  timeMine: { color: colors.lavender },
});
