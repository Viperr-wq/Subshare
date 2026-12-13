// Логотип SubShare: квадрат, буква «S» и точка — «ещё один участник подписки».
// Бренд чёрно-белый. Точка того же цвета, что и квадрат, а от квадрата её отделяет
// кольцо цвета фона. onDark — для тёмного фона: квадрат белый, буква чёрная.
import { StyleSheet, Text, View } from "react-native";

import { colors, fonts } from "../lib/theme";

export function Logo({ size = 56, onDark = false }) {
  const main = onDark ? colors.white : colors.black; // квадрат и точка
  const back = onDark ? colors.black : colors.white; // буква и кольцо вокруг точки
  return (
    <View style={{ width: size, height: size }}>
      <View style={[styles.box, { borderRadius: size * 0.3, backgroundColor: main }]}>
        <Text style={[styles.letter, { fontSize: size * 0.52, color: back }]}>S</Text>
      </View>
      <View
        style={[
          styles.dot,
          {
            width: size * 0.3,
            height: size * 0.3,
            borderRadius: size * 0.15,
            borderWidth: size * 0.05,
            top: -size * 0.06,
            right: -size * 0.06,
            backgroundColor: main,
            borderColor: back,
          },
        ]}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  box: { flex: 1, alignItems: "center", justifyContent: "center" },
  letter: { fontFamily: fonts.heading, marginTop: -2 },
  dot: { position: "absolute" },
});
