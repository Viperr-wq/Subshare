// Вкладка «Чаты»: личные переписки — с авторами анкет из «Поиска» и с теми, кому написали
// по номеру телефона (кнопка «Написать по номеру»). Сначала — свежие.
// Пока вкладка открыта, список сам обновляется раз в несколько секунд.
import { Ionicons } from "@expo/vector-icons";
import { router, useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { AppState, Pressable, StyleSheet, Text, View } from "react-native";

import { Avatar } from "../../components/Avatar";
import { Button } from "../../components/Button";
import { Card } from "../../components/Card";
import { Screen } from "../../components/Screen";
import { EmptyState, ErrorView, Loading } from "../../components/States";
import { UnreadBadge } from "../../components/UnreadBadge";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { dayLabel, formatTime, localDay } from "../../lib/format";
import { t } from "../../lib/i18n";
import { colors, fonts } from "../../lib/theme";
import { useLoad } from "../../lib/useLoad";

const REFRESH_MS = 10000; // как часто обновлять список, пока вкладка открыта

export default function ChatsScreen() {
  const { user } = useAuth();
  const { data: chats, error, loading, reload } = useLoad(() => api.getChats(), [user?.id]);
  const [refreshing, setRefreshing] = useState(false);

  // Вдруг кто-то написал, пока список открыт
  useFocusEffect(
    useCallback(() => {
      const timer = setInterval(() => {
        if (AppState.currentState !== "background") reload();
      }, REFRESH_MS);
      return () => clearInterval(timer);
    }, [reload])
  );

  async function refresh() {
    setRefreshing(true);
    await reload();
    setRefreshing(false);
  }

  if (!user) return null;
  if (!chats && loading) return <Loading />;
  if (!chats && error) return <ErrorView message={error} onRetry={reload} />;

  return (
    <Screen safeTop refreshing={refreshing} onRefresh={refresh}>
      <Text style={styles.title}>{t("Чаты")}</Text>

      <Button
        title={t("Написать по номеру")}
        icon="keypad-outline"
        variant="secondary"
        onPress={() => router.push("/chat/new")}
      />

      {chats.length === 0 ? (
        <Card>
          <EmptyState
            icon="chatbubbles-outline"
            title={t("Пока нет переписок")}
            text={t("Напишите автору анкеты из «Поиска» или человеку по номеру телефона — переписка появится здесь.")}
            action={
              <Button
                title={t("К поиску")}
                icon="people-outline"
                small
                onPress={() => router.navigate("/search")}
              />
            }
          />
        </Card>
      ) : (
        <Card style={styles.list}>
          {chats.map((chat, index) => (
            <ChatRow key={chat.user_id} chat={chat} last={index === chats.length - 1} />
          ))}
        </Card>
      )}
    </Screen>
  );
}

// Строка переписки: кружок, имя, последнее сообщение и сколько новых
function ChatRow({ chat, last }) {
  const preview = chat.last_is_invite ? t("Приглашение в группу") : chat.last_text;
  // Сегодня — время, раньше — день («Вчера», «5 ноября»)
  const today = localDay(chat.last_at) === localDay(new Date());
  return (
    <Pressable
      onPress={() => router.push(`/chat/${chat.user_id}`)}
      style={({ pressed, hovered }) => [
        styles.row,
        !last && styles.rowBorder,
        hovered && styles.hovered,
        pressed && styles.pressed,
      ]}
    >
      <Avatar name={chat.user_name} id={chat.user_id} size={46} />
      <View style={styles.rowText}>
        <View style={styles.rowTop}>
          <Text style={styles.name} numberOfLines={1}>
            {chat.user_name}
          </Text>
          <Text style={styles.time}>{today ? formatTime(chat.last_at) : dayLabel(chat.last_at)}</Text>
        </View>
        <View style={styles.rowBottom}>
          {chat.blocked_by_me ? <Ionicons name="ban" size={14} color={colors.textMuted} /> : null}
          <Text style={[styles.preview, chat.unread > 0 && styles.previewUnread]} numberOfLines={1}>
            {chat.last_from_me ? `${t("Вы:")} ` : ""}
            {preview}
          </Text>
          {chat.unread > 0 ? <UnreadBadge count={chat.unread} /> : null}
        </View>
      </View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  title: { fontFamily: fonts.heading, fontSize: 26, color: colors.text },
  list: { padding: 0, overflow: "hidden" },
  row: { flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 12, paddingHorizontal: 16 },
  rowBorder: { borderBottomWidth: 1, borderBottomColor: "#EEEEEE" },
  hovered: { backgroundColor: "#F7F7F7" },
  pressed: { opacity: 0.75 },
  rowText: { flex: 1, gap: 3 },
  rowTop: { flexDirection: "row", alignItems: "center", gap: 8 },
  name: { flex: 1, fontFamily: fonts.semibold, fontSize: 16, color: colors.text },
  time: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.textMuted },
  rowBottom: { flexDirection: "row", alignItems: "center", gap: 8 },
  preview: { flex: 1, fontFamily: fonts.regular, fontSize: 14, color: colors.textMuted },
  previewUnread: { fontFamily: fonts.medium, color: colors.text },
});
