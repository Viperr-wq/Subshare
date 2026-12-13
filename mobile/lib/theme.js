// Цвета, шрифты и размеры бренда SubShare — их используют все экраны.
// Хотите поменять цвет кнопок или фона — меняйте здесь, а не в каждом экране.

export const colors = {
  // Бренд чёрно-белый (решение команды, декабрь 2026): чёрный, белый и оттенки серого.
  // Цветные только статусы платежей и ошибки — по ним сразу видно, что случилось.
  black: "#111111", // тёмный фон, кнопки, основной текст
  white: "#FFFFFF",
  cloud: "#F3F3F3", // светлый фон экранов
  silver: "#B5B5B5", // второстепенный текст на чёрном, пустые звёзды

  text: "#111111",
  textMuted: "#666666", // второстепенный текст
  border: "#E3E3E3",

  // Статусы платежей
  paid: "#35DAB9",
  paidText: "#0E8A72", // «оплачено» текстом и значком на белом
  pending: "#FFC857",
  overdue: "#FF6B6B",

  star: "#111111", // звёзды оценок
};

// Названия шрифтов — такие же, как в useFonts в app/_layout.js
export const fonts = {
  heading: "Unbounded_700Bold", // заголовки
  headingSemi: "Unbounded_600SemiBold",
  regular: "Onest_400Regular", // обычный текст
  medium: "Onest_500Medium",
  semibold: "Onest_600SemiBold",
  bold: "Onest_700Bold",
};

export const radius = { s: 10, m: 16, l: 24, round: 999 };

// Мягкая тень для карточек (работает и на телефоне, и в браузере)
export const shadow = {
  boxShadow: "0px 6px 18px rgba(16, 23, 39, 0.08)",
};
