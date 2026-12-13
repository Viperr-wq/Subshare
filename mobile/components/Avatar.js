// Кружок с инициалами человека. Цвет зависит от id, поэтому у каждого он свой
// и не меняется между экранами.
import { StyleSheet, Text, View } from "react-native";

import { initials } from "../lib/format";
import { colors, fonts } from "../lib/theme";

// Бренд чёрно-белый: аватарки — оттенки серого, белая буква на них хорошо читается
const PALETTE = ["#111111", "#3A3A3A", "#5A5A5A", "#262626", "#4A4A4A", "#6A6A6A"];

// Цвет человека — тот же, что у его кружка (в чате им же написано его имя)
export function avatarColor(id = 0) {
  return PALETTE[Math.abs(id) % PALETTE.length];
}

export function Avatar({ name, id = 0, size = 40 }) {
  const background = avatarColor(id);
  return (
    <View
      style={[
        styles.circle,
        { width: size, height: size, borderRadius: size / 2, backgroundColor: background },
      ]}
    >
      <Text style={[styles.text, { fontSize: size * 0.38 }]}>{initials(name)}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  circle: { alignItems: "center", justifyContent: "center" },
  text: { fontFamily: fonts.semibold, color: colors.white },
});
