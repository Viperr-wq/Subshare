// Нижние вкладки: «Подписки», «Платежи», «Поиск», «Чаты», «Профиль».
// На «Чатах» — число новых личных сообщений.
import { Ionicons } from "@expo/vector-icons";
import { Tabs, useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { AppState } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "../../lib/api";
import { colors, fonts } from "../../lib/theme";
import { t } from "../../lib/i18n";

const UNREAD_MS = 30000; // как часто спрашивать сервер, сколько новых личных сообщений

export default function TabsLayout() {
  const insets = useSafeAreaInsets();
  const unread = useUnreadChats();
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: colors.sapphire,
        tabBarInactiveTintColor: "#8A92AD",
        tabBarLabelStyle: { fontFamily: fonts.medium, fontSize: 12 },
        // Стандартной высоты панели шрифту Onest не хватает — подписи обрезались снизу.
        // insets.bottom — место под полоску «домой» внизу экрана у новых телефонов.
        tabBarStyle: {
          backgroundColor: colors.white,
          borderTopColor: colors.border,
          height: 62 + insets.bottom,
        },
        sceneStyle: { backgroundColor: colors.cloud },
      }}
    >
      <Tabs.Screen
        name="index"
        options={{
          title: t("Подписки"),
          tabBarIcon: ({ color, size }) => <Ionicons name="albums" color={color} size={size} />,
        }}
      />
      <Tabs.Screen
        name="payments"
        options={{
          title: t("Платежи"),
          tabBarIcon: ({ color, size }) => <Ionicons name="wallet" color={color} size={size} />,
        }}
      />
      <Tabs.Screen
        name="search"
        options={{
          title: t("Поиск"),
          tabBarIcon: ({ color, size }) => <Ionicons name="people" color={color} size={size} />,
        }}
      />
      <Tabs.Screen
        name="chats"
        options={{
          title: t("Чаты"),
          tabBarIcon: ({ color, size }) => <Ionicons name="chatbubbles" color={color} size={size} />,
          tabBarBadge: unread > 0 ? (unread > 99 ? "99+" : unread) : undefined,
          tabBarBadgeStyle: { backgroundColor: colors.sapphire, fontFamily: fonts.bold, fontSize: 11 },
        }}
      />
      <Tabs.Screen
        name="profile"
        options={{
          title: t("Профиль"),
          tabBarIcon: ({ color, size }) => (
            <Ionicons name="person-circle" color={color} size={size} />
          ),
        }}
      />
    </Tabs>
  );
}

// Сколько новых личных сообщений. Спрашиваем сервер, пока открыты вкладки: сразу, как
// на них вернулись (например, из переписки), и потом раз в полминуты
function useUnreadChats() {
  const [count, setCount] = useState(0);
  useFocusEffect(
    useCallback(() => {
      let active = true;
      let timer = null;
      async function tick() {
        // Приложение свёрнуто (или вкладка браузера скрыта) — сервер зря не спрашиваем
        if (AppState.currentState !== "background") {
          try {
            const data = await api.getUnreadChats();
            if (active) setCount(data.count);
          } catch {
            // нет связи — число обновится в следующий раз
          }
        }
        if (active) timer = setTimeout(tick, UNREAD_MS);
      }
      tick();
      return () => {
        active = false;
        clearTimeout(timer);
      };
    }, [])
  );
  return count;
}
