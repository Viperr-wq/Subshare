// Цветная плашка статуса: «Оплачено», «Ждём оплату», «Просрочено», «Владелец».
// Подписи переводятся при показе (t), поэтому здесь они по-русски.
import { Ionicons } from "@expo/vector-icons";
import { StyleSheet, Text, View } from "react-native";

import { t } from "../lib/i18n";
import { colors, fonts, radius } from "../lib/theme";

const STATES = {
  paid: { label: "Оплачено", icon: "checkmark-circle", background: "#DDF8F2", text: "#0E8A72" },
  sent: { label: "Ждёт подтверждения", icon: "hourglass", background: "#ECECEC", text: colors.black },
  pending: { label: "Ждём оплату", icon: "time", background: "#FFF3D6", text: "#9A6A00" },
  overdue: { label: "Просрочено", icon: "alert-circle", background: "#FFE4E4", text: "#D63C3C" },
  owner: { label: "Владелец", icon: "star", background: colors.black, text: colors.white },
  none: { label: "Счёт не выставлен", icon: "remove-circle-outline", background: "#EEEEEE", text: colors.textMuted },
};

// Статус платежа с сервера → ключ для плашки: "paid" | "sent" | "pending" | "overdue".
// sent — участник перевёл деньги, владелец ещё не подтвердил
export function paymentState(payment) {
  if (!payment) return "none";
  if (payment.status === "paid") return "paid";
  if (payment.status === "sent") return "sent";
  return payment.is_overdue ? "overdue" : "pending";
}

// state — ключ из STATES; label — свой текст вместо стандартного (необязательно)
export function StatusBadge({ state, label, style }) {
  const s = STATES[state] || STATES.none;
  return (
    <View style={[styles.badge, { backgroundColor: s.background }, style]}>
      <Ionicons name={s.icon} size={14} color={s.text} />
      <Text style={[styles.text, { color: s.text }]}>{label || t(s.label)}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  badge: {
    flexDirection: "row",
    alignItems: "center",
    alignSelf: "flex-start",
    gap: 4,
    paddingVertical: 4,
    paddingHorizontal: 10,
    borderRadius: radius.round,
  },
  text: { fontFamily: fonts.semibold, fontSize: 12.5 },
});
