// Рейтинг человека: звезда, средняя оценка и число оценок — «★ 4,5 · 3 оценки».
// Оценки ставят участники его групп (см. «Оценки» на экране группы).
import { Ionicons } from "@expo/vector-icons";
import { StyleSheet, Text, View } from "react-native";

import { formatRating, plural } from "../lib/format";
import { t } from "../lib/i18n";
import { colors, fonts } from "../lib/theme";

export function Rating({ rating, count, style }) {
  return (
    <View style={[styles.row, style]}>
      <Ionicons name="star" size={14} color={count ? colors.star : colors.lavender} />
      <Text style={styles.text}>
        {count
          ? `${formatRating(rating)} · ${count} ${plural(count, "оценка", "оценки", "оценок")}`
          : t("Пока нет оценок")}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center", gap: 5 },
  text: { fontFamily: fonts.medium, fontSize: 13.5, color: colors.textMuted },
});
