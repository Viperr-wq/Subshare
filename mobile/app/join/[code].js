// Экран приглашения. Сюда ведёт ссылка, которую владелец группы отправил в общий чат:
// https://…/app/join/<код>. Экран видно и без входа: человек сначала видит, куда его зовут
// и сколько платить, а потом входит и вступает одной кнопкой (см. lib/invite.js).
import { Ionicons } from "@expo/vector-icons";
import { router, useLocalSearchParams } from "expo-router";
import { useState } from "react";
import { StyleSheet, Text, View } from "react-native";

import { Button } from "../../components/Button";
import { Card } from "../../components/Card";
import { Screen } from "../../components/Screen";
import { ServiceIcon } from "../../components/ServiceIcon";
import { EmptyState, ErrorView, Loading } from "../../components/States";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatMoney } from "../../lib/format";
import { t } from "../../lib/i18n";
import { rememberInvite } from "../../lib/invite";
import { colors, fonts, radius } from "../../lib/theme";
import { useLoad } from "../../lib/useLoad";

export default function JoinScreen() {
  const { code } = useLocalSearchParams();
  const { user } = useAuth();
  const [serverError, setServerError] = useState(null);

  // Ссылку заменили или в ней ошибка — сервер ответит 404: вместо данных будет null
  const { data: invite, error, loading, reload } = useLoad(
    () =>
      api.getInvitation(code).catch((e) => {
        if (e.status === 404) return null;
        throw e;
      }),
    [code]
  );

  if (!invite && loading) return <Loading />;
  if (!invite && error) return <ErrorView message={error} onRetry={reload} />;
  if (!invite) {
    return (
      <Screen contentStyle={styles.centered}>
        <EmptyState
          icon="link-outline"
          title={t("Приглашение не работает")}
          text={t("Владелец сделал новую ссылку или в ссылке ошибка. Попросите прислать её ещё раз.")}
        />
      </Screen>
    );
  }

  const isFull = invite.members_count >= invite.max_members;

  async function join() {
    setServerError(null);
    try {
      const group = await api.joinGroup(code);
      router.replace(`/group/${group.id}`);
    } catch (e) {
      setServerError(e.message); // например, группа заполнилась, пока человек входил
    }
  }

  // Ещё не вошли: запоминаем приглашение и идём входить — после входа главный экран вернёт сюда
  function signIn() {
    rememberInvite(code);
    router.push("/welcome");
  }

  return (
    <Screen>
      <Card style={styles.groupCard}>
        <ServiceIcon serviceName={invite.service_name} size={56} />
        {/* Имена — шрифтом Onest: в Unbounded нет казахских букв */}
        <Text style={styles.invites}>
          {t("{name} приглашает вас в группу", { name: invite.owner_name })}
        </Text>
        <Text style={styles.groupName}>{invite.group_name}</Text>
        <Text style={styles.meta}>
          {invite.service_name} ·{" "}
          {t("{count} из {max} участников", { count: invite.members_count, max: invite.max_members })}
        </Text>
      </Card>

      <Card style={styles.shareCard}>
        <Text style={styles.shareLabel}>{t("Ваша доля")}</Text>
        <Text style={styles.share}>
          {formatMoney(invite.share)} <Text style={styles.perMonth}>{t("в месяц")}</Text>
        </Text>
        <Text style={styles.meta}>
          {t("Переводите её владельцу до {day}-го числа каждого месяца — в Kaspi или любом банке по номеру телефона.", { day: invite.billing_day })}
        </Text>
      </Card>

      {isFull ? (
        <EmptyState
          icon="people-outline"
          title={t("Группа заполнена")}
          text={t("Свободных мест нет. Попросите владельца увеличить лимит участников.")}
        />
      ) : user ? (
        <Button title={t("Вступить в группу")} icon="person-add" onPress={join} />
      ) : (
        <Button title={t("Войти, чтобы вступить")} icon="log-in-outline" onPress={signIn} />
      )}

      {serverError ? (
        <View style={styles.errorNote}>
          <Ionicons name="alert-circle" size={18} color={colors.overdue} />
          <Text style={styles.errorNoteText}>{serverError}</Text>
        </View>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  centered: { flexGrow: 1, justifyContent: "center" },
  groupCard: { alignItems: "center", gap: 8, paddingVertical: 24 },
  invites: { fontFamily: fonts.medium, fontSize: 15, color: colors.textMuted, textAlign: "center" },
  groupName: { fontFamily: fonts.bold, fontSize: 22, color: colors.text, textAlign: "center" },
  meta: { fontFamily: fonts.regular, fontSize: 14, lineHeight: 20, color: colors.textMuted, textAlign: "center" },
  shareCard: { alignItems: "center", gap: 6 },
  shareLabel: { fontFamily: fonts.medium, fontSize: 14, color: colors.textMuted },
  share: { fontFamily: fonts.heading, fontSize: 28, color: colors.sapphire },
  perMonth: { fontFamily: fonts.medium, fontSize: 15, color: colors.textMuted },
  errorNote: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    paddingVertical: 10,
    paddingHorizontal: 14,
    borderRadius: radius.m,
    backgroundColor: "rgba(255, 107, 107, 0.12)",
  },
  errorNoteText: { flex: 1, fontFamily: fonts.medium, fontSize: 14, lineHeight: 19, color: colors.text },
});
