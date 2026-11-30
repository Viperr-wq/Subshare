// Экран «Написать по номеру» — кнопка во вкладке «Чаты». Номер и первое сообщение: если у человека
// есть SubShare, переписка начнётся, и вместо этого экрана откроется чат с ним. Так можно написать
// и тому, у кого нет анкеты, — например, участнику своей группы.
import { Ionicons } from "@expo/vector-icons";
import { router, useNavigation } from "expo-router";
import { useState } from "react";
import { StyleSheet, Text, View } from "react-native";

import { Button } from "../../components/Button";
import { Field, PhoneField } from "../../components/Field";
import { Screen } from "../../components/Screen";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { t } from "../../lib/i18n";
import { colors, fonts, radius } from "../../lib/theme";

const MAX_TEXT = 1000; // длиннее сообщение сервер не примет (app/schemas.py)

export default function NewChatScreen() {
  const { user } = useAuth();
  const navigation = useNavigation();
  const [phone, setPhone] = useState(""); // 10 цифр без +7: "7010000002"
  const [text, setText] = useState("");
  const [showErrors, setShowErrors] = useState(false); // ошибки видны после первого нажатия «Отправить»
  const [serverError, setServerError] = useState(null);
  const [sending, setSending] = useState(false);

  if (!user) return null;

  const errors = {};
  if (phone.length !== 10) {
    errors.phone = phone ? t("В номере должно быть 10 цифр после +7") : t("Введите номер телефона");
  }
  if (!text.trim()) errors.text = t("Напишите сообщение");

  async function handleSend() {
    setShowErrors(true);
    setServerError(null);
    if (Object.keys(errors).length > 0 || sending) return;
    setSending(true);
    try {
      const person = await api.sendDirectByPhone(`+7${phone}`, text.trim());
      // Пока ждали сервер, человек мог уйти с этого экрана — тогда никуда не переходим
      if (navigation.isFocused()) router.replace(`/chat/${person.id}`);
    } catch (e) {
      // Например, человека с таким номером нет в SubShare или он вас заблокировал
      setServerError(e.message);
    } finally {
      setSending(false);
    }
  }

  return (
    <Screen>
      <Text style={styles.hint}>
        {t("Если у человека есть SubShare, он получит сообщение, а переписка появится во вкладке «Чаты».")}
      </Text>

      <PhoneField value={phone} onChangeText={setPhone} error={showErrors ? errors.phone : null} />
      <Field
        label={t("Сообщение")}
        value={text}
        onChangeText={setText}
        multiline
        maxLength={MAX_TEXT}
        error={showErrors ? errors.text : null}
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
  textArea: { minHeight: 110, paddingTop: 14, paddingBottom: 14, textAlignVertical: "top" },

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
