// Экран «Оставить отзыв» (Профиль → «Оставить отзыв»): оценка от 1 до 5 и текст.
// Отзыв получает команда SubShare: он виден на странице admin.html, а бот пишет о нём в Telegram.
import { Ionicons } from "@expo/vector-icons";
import { router } from "expo-router";
import { useState } from "react";
import { StyleSheet, Text, View } from "react-native";

import { Button } from "../components/Button";
import { Field } from "../components/Field";
import { Screen } from "../components/Screen";
import { Stars } from "../components/Stars";
import { api } from "../lib/api";
import { useDialogs } from "../lib/dialogs";
import { t } from "../lib/i18n";
import { colors, fonts, radius } from "../lib/theme";

const MAX_TEXT = 1000; // длиннее отзыв сервер не примет (app/schemas.py)

export default function FeedbackScreen() {
  const { toast } = useDialogs();
  const [stars, setStars] = useState(0);
  const [text, setText] = useState("");
  const [showErrors, setShowErrors] = useState(false); // ошибка видна после первого нажатия «Отправить»
  const [serverError, setServerError] = useState(null);
  const [sending, setSending] = useState(false);

  const starsError = stars === 0 ? t("Поставьте оценку от 1 до 5") : null;

  async function handleSend() {
    setShowErrors(true);
    setServerError(null);
    if (starsError || sending) return;
    setSending(true);
    try {
      await api.sendFeedback(stars, text.trim());
      toast(t("Спасибо за отзыв!"));
      if (router.canGoBack()) router.back();
      else router.replace("/profile");
    } catch (e) {
      setServerError(e.message);
    } finally {
      setSending(false);
    }
  }

  return (
    <Screen>
      <Text style={styles.hint}>
        {t("Расскажите, что вам нравится в SubShare и что улучшить. Отзыв прочитает команда.")}
      </Text>

      <View style={styles.rate}>
        <Text style={styles.label}>{t("Ваша оценка")}</Text>
        <Stars value={stars} size={34} onSelect={setStars} />
        {showErrors && starsError ? <Text style={styles.error}>{starsError}</Text> : null}
      </View>

      <Field
        label={t("Отзыв")}
        value={text}
        onChangeText={setText}
        multiline
        maxLength={MAX_TEXT}
        inputStyle={styles.textArea}
      />

      {serverError ? (
        <View style={styles.errorNote}>
          <Ionicons name="alert-circle" size={18} color={colors.overdue} />
          <Text style={styles.errorNoteText}>{serverError}</Text>
        </View>
      ) : null}

      <Button title={t("Отправить")} icon="send" onPress={handleSend} disabled={sending} />
    </Screen>
  );
}

const styles = StyleSheet.create({
  hint: { fontFamily: fonts.regular, fontSize: 14.5, lineHeight: 21, color: colors.textMuted },
  rate: { gap: 10 },
  label: { fontFamily: fonts.medium, fontSize: 14, color: colors.text },
  error: { fontFamily: fonts.regular, fontSize: 13, color: "#D63C3C" },
  textArea: { minHeight: 120, paddingTop: 14, paddingBottom: 14, textAlignVertical: "top" },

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
