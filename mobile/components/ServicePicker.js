// Выбор подписки «чипами»: значок и название, два в ряд, в конце — «Другое».
// Используется на экранах «Новая группа» и «Новая анкета».
//
//   <ServicePicker selected={choice} onSelect={(service) => setChoice(service.name)} />
import { Pressable, StyleSheet, Text, View } from "react-native";

import { ServiceIcon } from "./ServiceIcon";
import { t } from "../lib/i18n";
import { OTHER_SERVICE, SERVICES } from "../lib/services";
import { colors, fonts, radius } from "../lib/theme";

const ALL_SERVICES = [...SERVICES, OTHER_SERVICE];
// Лаванда из theme.js (#C3CEFA) с прозрачностью 30%: на светлом фоне экрана — нежно-голубой
const LAVENDER_SOFT = "rgba(195, 206, 250, 0.3)";

// selected — название выбранного сервиса; onSelect получает сервис из lib/services.js
export function ServicePicker({ selected, onSelect }) {
  return (
    <View style={styles.grid}>
      {ALL_SERVICES.map((service) => (
        <ServiceChip
          key={service.name}
          service={service}
          selected={service.name === selected}
          onPress={() => onSelect(service)}
        />
      ))}
    </View>
  );
}

// «Чип» подписки: значок и название. Выбранный — с синей рамкой.
function ServiceChip({ service, selected, onPress }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ selected }}
      style={({ pressed, hovered }) => [
        styles.chip,
        hovered && styles.chipHovered,
        selected && styles.chipSelected,
        pressed && styles.chipPressed,
      ]}
    >
      <ServiceIcon serviceName={service.name} size={28} />
      <Text style={[styles.chipText, selected && styles.chipTextSelected]} numberOfLines={2}>
        {t(service.name)}
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  grid: { flexDirection: "row", flexWrap: "wrap", gap: 10 },
  chip: {
    flexGrow: 1,
    flexBasis: "40%", // два «чипа» в ряд; последний растягивается на всю ширину
    minHeight: 54,
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    paddingVertical: 10,
    paddingHorizontal: 12,
    borderRadius: radius.m,
    borderWidth: 1.5,
    borderColor: colors.border,
    backgroundColor: colors.white,
  },
  chipHovered: { borderColor: colors.lavender },
  chipSelected: { borderColor: colors.sapphire, backgroundColor: LAVENDER_SOFT },
  chipPressed: { opacity: 0.8, transform: [{ scale: 0.98 }] },
  chipText: { flexShrink: 1, fontFamily: fonts.medium, fontSize: 14.5, color: colors.text },
  chipTextSelected: { fontFamily: fonts.semibold, color: colors.sapphire },
});
