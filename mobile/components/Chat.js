// Общие детали двух чатов — чата группы (app/group/[id]/chat.js) и личного чата
// (app/chat/[userId].js): поле ввода внизу (с полоской «изменение» или «ответ»), дата над
// сообщениями одного дня, время с пометкой «изменено», цитата в ответе, закреплённое
// сообщение вверху и строки списка.
import { Ionicons } from "@expo/vector-icons";
import { useEffect, useRef, useState } from "react";
import { ActivityIndicator, Keyboard, Platform, Pressable, StyleSheet, Text, TextInput, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useDialogs } from "../lib/dialogs";
import { dayLabel, formatTime, localDay } from "../lib/format";
import { t } from "../lib/i18n";
import { colors, fonts, radius } from "../lib/theme";

const MAX_LENGTH = 1000; // длиннее сообщение сервер не примет (app/schemas.py)
const INPUT_MIN = 44; // высота поля ввода: одна строка…
const INPUT_MAX = 120; // …и не больше пяти — дальше текст прокручивается

// Строки списка: сообщения, а над первым сообщением каждого дня — дата.
// Список перевёрнут (inverted): новые сообщения внизу, у поля ввода, — поэтому
// строки в нём идут от новых к старым.
// sameAuthor(a, b) — написал ли их один человек: тогда второе сообщение — продолжение
// первого (continued), без имени и кружка автора
export function chatRows(messages, sameAuthor) {
  const rows = [];
  messages.forEach((message, index) => {
    const previous = messages[index - 1];
    const day = localDay(message.created_at);
    const newDay = !previous || localDay(previous.created_at) !== day;
    if (newDay) rows.push({ key: `day-${day}`, day: message.created_at });
    const continued = !newDay && sameAuthor(previous, message);
    rows.push({ key: `message-${message.id}`, message, continued });
  });
  return rows.reverse();
}

// Дата над сообщениями одного дня: «Сегодня», «Вчера», «5 ноября»
export function DayLabel({ date }) {
  return (
    <View style={styles.day}>
      <Text style={styles.dayText}>{dayLabel(date)}</Text>
    </View>
  );
}

// Поле ввода и кнопка «Отправить». В браузере Enter отправляет сообщение,
// а Shift+Enter переносит строку.
// editing — своё сообщение, которое сейчас меняют: над полем полоска «Изменение сообщения»,
// а кнопка — «Сохранить». replyTo — сообщение, на которое отвечают: полоска «Ответ: имя»
// (replyName — его автор; null — это ваше сообщение). Крестик (или Esc в браузере) — onCancel
export function ChatInput({ value, onChange, onSend, sending, editing = null, replyTo = null, replyName = null, onCancel }) {
  const insets = useSafeAreaInsets();
  const keyboardShown = useKeyboardShown();
  const inputRef = useRef(null);
  // Высота поля ввода в браузере: там оно само не растёт вместе с текстом (на телефоне — растёт)
  const [webInputHeight, setWebInputHeight] = useState(INPUT_MIN);
  const canSend = value.trim().length > 0 && !sending;
  let banner = null;
  if (editing) {
    banner = { key: `edit-${editing.id}`, icon: "create-outline", title: t("Изменение сообщения"), text: editing.text };
  } else if (replyTo) {
    banner = {
      key: `reply-${replyTo.id}`,
      icon: "arrow-undo-outline",
      title: replyName ? t("Ответ: {name}", { name: replyName }) : t("Ответ на своё сообщение"),
      text: previewText(replyTo),
    };
  }

  // Начали менять сообщение или отвечать — сразу ставим курсор в поле
  useEffect(() => {
    if (banner) inputRef.current?.focus();
  }, [banner?.key]);

  function handleKeyPress(event) {
    const { key, shiftKey, isComposing } = event.nativeEvent;
    if (Platform.OS !== "web" || isComposing) return;
    if (key === "Enter" && !shiftKey) {
      event.preventDefault();
      onSend();
    }
    if (key === "Escape" && banner) onCancel(); // Esc — передумали
  }

  // Когда клавиатура закрыта, снизу — место под «полоску домой» телефона
  return (
    <View style={[styles.inputBar, { paddingBottom: keyboardShown ? 10 : Math.max(insets.bottom, 10) }]}>
      {banner ? (
        <View style={styles.banner}>
          <Ionicons name={banner.icon} size={18} color={colors.sapphire} />
          <View style={styles.bannerText}>
            <Text style={styles.bannerTitle} numberOfLines={1}>
              {banner.title}
            </Text>
            <Text style={styles.bannerPreview} numberOfLines={1}>
              {banner.text}
            </Text>
          </View>
          <Pressable
            onPress={onCancel}
            hitSlop={10}
            accessibilityRole="button"
            accessibilityLabel={t("Отмена")}
            style={({ pressed }) => pressed && styles.pressed}
          >
            <Ionicons name="close" size={20} color={colors.textMuted} />
          </Pressable>
        </View>
      ) : null}
      <View style={styles.inputRow}>
        <TextInput
          ref={inputRef}
          value={value}
          onChangeText={onChange}
          placeholder={t("Сообщение")}
          placeholderTextColor="#9AA2BC"
          accessibilityLabel={t("Сообщение")}
          multiline
          maxLength={MAX_LENGTH}
          onKeyPress={handleKeyPress}
          rows={Platform.OS === "web" ? 1 : undefined} // в браузере поле сначала в одну строку
          onContentSizeChange={(event) => {
            const height = event.nativeEvent.contentSize.height;
            setWebInputHeight(Math.min(INPUT_MAX, Math.max(INPUT_MIN, Math.ceil(height))));
          }}
          style={[styles.input, Platform.OS === "web" && { height: value ? webInputHeight : INPUT_MIN }]}
        />
        <Pressable
          onPress={onSend}
          disabled={!canSend}
          accessibilityRole="button"
          accessibilityLabel={editing ? t("Сохранить") : t("Отправить")}
          style={({ pressed }) => [styles.send, !canSend && styles.sendDisabled, pressed && styles.pressed]}
        >
          {sending ? (
            <ActivityIndicator size="small" color={colors.white} />
          ) : (
            <Ionicons name={editing ? "checkmark" : "send"} size={editing ? 22 : 19} color={colors.white} />
          )}
        </Pressable>
      </View>
    </View>
  );
}

// Время под сообщением, у изменённого — с пометкой: «изменено 14:05»
export function messageTime(message) {
  return message.edited ? `${t("изменено")} ${formatTime(message.created_at)}` : formatTime(message.created_at);
}

// Короткий текст сообщения — для цитаты, полоски «Ответ» и закреплённого.
// У приглашения в группу (личный чат) текста нет
export function previewText(message) {
  return message.invite_group_id || message.invite ? t("Приглашение в группу") : message.text;
}

// Цитата над ответом: кто написал исходное сообщение и его начало. Нажатие — прокрутить
// к исходному (onPress). Исходное удалили — «Сообщение удалено», нажать нельзя
export function ReplyQuote({ message, myId, mine, onPress }) {
  const reply = message.reply_to;
  const name = reply ? (reply.user_id === myId ? t("Вы") : reply.user_name) : null;
  return (
    <Pressable
      onPress={reply ? onPress : null}
      disabled={!reply}
      style={({ pressed }) => [styles.quote, mine && styles.quoteMine, pressed && styles.pressed]}
    >
      {name ? (
        <Text style={[styles.quoteName, mine && styles.quoteNameMine]} numberOfLines={1}>
          {name}
        </Text>
      ) : null}
      <Text style={[styles.quoteText, mine && styles.quoteTextMine, !reply && styles.quoteDeleted]} numberOfLines={2}>
        {reply ? previewText(reply) : t("Сообщение удалено")}
      </Text>
    </Pressable>
  );
}

// Закреплённое сообщение — полоска вверху чата. Нажатие — прокрутить к нему,
// крестик — открепить (его нет, если открепить нельзя: onUnpin = null)
export function PinnedBar({ message, onPress, onUnpin }) {
  return (
    <View style={styles.pinned}>
      <Pressable
        onPress={onPress}
        accessibilityRole="button"
        style={({ pressed }) => [styles.pinnedMain, pressed && styles.pressed]}
      >
        <Ionicons name="pin" size={18} color={colors.sapphire} />
        <View style={styles.bannerText}>
          <Text style={styles.bannerTitle}>{t("Закреплённое сообщение")}</Text>
          <Text style={styles.pinnedPreview} numberOfLines={1}>
            {previewText(message)}
          </Text>
        </View>
      </Pressable>
      {onUnpin ? (
        <Pressable
          onPress={onUnpin}
          hitSlop={10}
          accessibilityRole="button"
          accessibilityLabel={t("Открепить")}
          style={({ pressed }) => pressed && styles.pressed}
        >
          <Ionicons name="close" size={20} color={colors.textMuted} />
        </Pressable>
      ) : null}
    </View>
  );
}

// Прокрутка к сообщению — из цитаты в ответе или из закреплённого. Найденное сообщение
// на полторы секунды подсвечивается (highlight — его id). Если его нет среди загруженных
// (оно выше в переписке), подсказываем прокрутить вверх.
// listRef и onScrollToIndexFailed отдаются списку сообщений (FlatList)
export function useJumpToMessage() {
  const { toast } = useDialogs();
  const listRef = useRef(null);
  const [highlight, setHighlight] = useState(null);
  const timer = useRef(null);
  const retries = useRef(0);

  useEffect(() => () => clearTimeout(timer.current), []); // ушли с экрана — подсветка не нужна

  function jumpTo(rows, messageId) {
    const index = rows.findIndex((row) => row.message?.id === messageId);
    if (index === -1) {
      toast(t("Это сообщение выше в переписке — прокрутите чат вверх"));
      return;
    }
    retries.current = 0;
    listRef.current?.scrollToIndex({ index, viewPosition: 0.5 });
    setHighlight(messageId);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setHighlight(null), 1500);
  }

  // Строку далеко от экрана список ещё не нарисовал и не знает, где она: сначала
  // прокручиваем примерно — по средней высоте строки, — а потом ещё раз точно
  function onScrollToIndexFailed(info) {
    if (retries.current >= 3) return;
    retries.current += 1;
    listRef.current?.scrollToOffset({ offset: info.averageItemLength * info.index, animated: false });
    setTimeout(() => listRef.current?.scrollToIndex({ index: info.index, viewPosition: 0.5 }), 100);
  }

  return { listRef, highlight, jumpTo, onScrollToIndexFailed };
}

// Видна ли клавиатура телефона. В браузере — всегда «нет»
function useKeyboardShown() {
  const [shown, setShown] = useState(false);
  useEffect(() => {
    const showEvent = Platform.OS === "ios" ? "keyboardWillShow" : "keyboardDidShow";
    const hideEvent = Platform.OS === "ios" ? "keyboardWillHide" : "keyboardDidHide";
    const onShow = Keyboard.addListener(showEvent, () => setShown(true));
    const onHide = Keyboard.addListener(hideEvent, () => setShown(false));
    return () => {
      onShow.remove();
      onHide.remove();
    };
  }, []);
  return shown;
}

const styles = StyleSheet.create({
  day: {
    alignSelf: "center",
    marginTop: 14,
    marginBottom: 4,
    paddingVertical: 4,
    paddingHorizontal: 12,
    borderRadius: radius.round,
    backgroundColor: "rgba(57, 89, 191, 0.1)",
  },
  dayText: { fontFamily: fonts.medium, fontSize: 12.5, color: colors.textMuted },

  inputBar: {
    gap: 8,
    paddingTop: 10,
    paddingHorizontal: 12,
    borderTopWidth: 1,
    borderTopColor: colors.border,
    backgroundColor: colors.white,
  },
  inputRow: { flexDirection: "row", alignItems: "flex-end", gap: 8 },
  // Полоска над полем ввода: «Изменение сообщения» или «Ответ: …»
  banner: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    paddingVertical: 6,
    paddingHorizontal: 10,
    borderLeftWidth: 3,
    borderLeftColor: colors.sapphire,
    borderRadius: 6,
    backgroundColor: colors.cloud,
  },
  bannerText: { flex: 1 },
  bannerTitle: { fontFamily: fonts.semibold, fontSize: 13, color: colors.sapphire },
  bannerPreview: { fontFamily: fonts.regular, fontSize: 13.5, color: colors.textMuted },

  // Цитата в ответе. В своём (синем) сообщении — светлая
  quote: {
    marginBottom: 4,
    paddingVertical: 4,
    paddingHorizontal: 8,
    borderLeftWidth: 3,
    borderLeftColor: colors.sapphire,
    borderRadius: 6,
    backgroundColor: "rgba(57, 89, 191, 0.08)",
  },
  quoteMine: { borderLeftColor: colors.white, backgroundColor: "rgba(255, 255, 255, 0.16)" },
  quoteName: { fontFamily: fonts.semibold, fontSize: 13, color: colors.sapphire },
  quoteNameMine: { color: colors.white },
  quoteText: { fontFamily: fonts.regular, fontSize: 13.5, lineHeight: 18, color: colors.textMuted },
  quoteTextMine: { color: colors.lavender },
  quoteDeleted: { fontStyle: "italic" },

  // Закреплённое сообщение вверху чата
  pinned: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    paddingVertical: 8,
    paddingHorizontal: 14,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
    backgroundColor: colors.white,
  },
  pinnedMain: { flex: 1, flexDirection: "row", alignItems: "center", gap: 10 },
  pinnedPreview: { fontFamily: fonts.regular, fontSize: 13.5, color: colors.text },
  input: {
    flex: 1,
    minHeight: INPUT_MIN,
    maxHeight: INPUT_MAX,
    paddingTop: 11,
    paddingBottom: 11,
    paddingHorizontal: 16,
    borderRadius: 22,
    backgroundColor: colors.cloud,
    fontFamily: fonts.regular,
    fontSize: 16,
    color: colors.text,
    textAlignVertical: "center",
    outlineStyle: "none", // убирает рамку браузера в веб-версии
  },
  send: {
    width: 44,
    height: 44,
    borderRadius: 22,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: colors.sapphire,
  },
  sendDisabled: { opacity: 0.4 },
  pressed: { opacity: 0.75 },
});
