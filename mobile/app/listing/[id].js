// Экран «Изменить анкету» — кнопка «Изменить» у своей анкеты во вкладке «Поиск».
// У анкеты «Ищу группу» можно поменять подписку и текст. У анкеты группы — только текст:
// подписка, доля новичка и свободные места берутся из самой группы.
import { Ionicons } from "@expo/vector-icons";
import { router, useLocalSearchParams, useNavigation } from "expo-router";
import { useState } from "react";
import { StyleSheet, Text, View } from "react-native";

import { Button } from "../../components/Button";
import { Field } from "../../components/Field";
import { Screen } from "../../components/Screen";
import { ServiceIcon } from "../../components/ServiceIcon";
import { ServicePicker } from "../../components/ServicePicker";
import { EmptyState, ErrorView, Loading } from "../../components/States";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { useDialogs } from "../../lib/dialogs";
import { t } from "../../lib/i18n";
import { findService, OTHER_SERVICE } from "../../lib/services";
import { colors, fonts, radius } from "../../lib/theme";
import { useLoad } from "../../lib/useLoad";

const MAX_TEXT = 300; // длиннее текст анкеты сервер не примет (app/schemas.py)

export default function EditListingScreen() {
  const { id } = useLocalSearchParams();
  const { user } = useAuth();
  // Свои анкеты сервер всегда присылает в общем списке (mine) — отдельный запрос не нужен
  const { data: listings, error, loading, reload } = useLoad(() => api.getListings(), [user?.id]);

  if (!user) return null;
  if (!listings && loading) return <Loading />;
  if (!listings && error) return <ErrorView message={error} onRetry={reload} />;

  const listing = listings.find((item) => item.mine && item.id === Number(id));
  if (!listing) {
    return (
      <Screen contentStyle={styles.centered}>
        <EmptyState
          icon="search-outline"
          title={t("Анкета не найдена")}
          text={t("Возможно, её уже удалили.")}
          action={<Button title={t("Назад")} icon="arrow-back" variant="secondary" small onPress={goBack} />}
        />
      </Screen>
    );
  }
  // Форма появляется, когда анкета уже загружена, — поэтому поля сразу заполнены
  return <EditForm key={listing.id} listing={listing} />;
}

function goBack() {
  if (router.canGoBack()) router.back();
  else router.replace("/search");
}

function EditForm({ listing }) {
  const { toast } = useDialogs();
  const navigation = useNavigation();
  const offer = listing.kind === "offer";
  // Подписка из списка — выделяем её «чип», иначе — «Другое» со своим названием
  const knownService = findService(listing.service_name);
  const [choice, setChoice] = useState(knownService ? knownService.name : OTHER_SERVICE.name);
  const [customService, setCustomService] = useState(knownService ? "" : listing.service_name);
  const [text, setText] = useState(listing.text);
  const [showErrors, setShowErrors] = useState(false); // ошибки видны после первого нажатия «Сохранить»
  const [serverError, setServerError] = useState(null);
  const [saving, setSaving] = useState(false);

  const isOther = choice === OTHER_SERVICE.name;
  const serviceName = isOther ? customService.trim() : choice;
  const serviceError = !offer && !serviceName ? t("Введите название сервиса") : null;

  async function handleSave() {
    setShowErrors(true);
    setServerError(null);
    if (serviceError || saving) return;
    // Отправляем только то, что поменяли
    const changes = {};
    if (text.trim() !== listing.text) changes.text = text.trim();
    if (!offer && serviceName !== listing.service_name) changes.service_name = serviceName;
    if (Object.keys(changes).length === 0) return goBack();
    setSaving(true);
    try {
      await api.updateListing(listing.id, changes);
      toast(t("Изменения сохранены"));
      // Пока ждали сервер, человек мог уйти с этого экрана — тогда никуда не переходим
      if (navigation.isFocused()) goBack();
    } catch (e) {
      setServerError(e.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <Screen>
      {offer ? (
        <View style={styles.group}>
          <ServiceIcon serviceName={listing.service_name} size={40} />
          <View style={styles.groupText}>
            <Text style={styles.groupName} numberOfLines={1}>
              {listing.group?.group_name || listing.service_name}
            </Text>
            <Text style={styles.hint}>
              {t("Подписка, доля новичка и места берутся из группы: их меняют в настройках группы.")}
            </Text>
          </View>
        </View>
      ) : (
        <>
          <Text style={styles.sectionTitle}>{t("Какую подписку хотите разделить?")}</Text>
          <ServicePicker selected={choice} onSelect={(service) => setChoice(service.name)} />
          {isOther ? (
            <Field
              label={t("Название сервиса")}
              value={customService}
              onChangeText={setCustomService}
              maxLength={100}
              error={showErrors ? serviceError : null}
            />
          ) : null}
        </>
      )}

      <Field
        label={offer ? t("Пара слов о группе") : t("Пара слов о себе")}
        value={text}
        onChangeText={setText}
        multiline
        maxLength={MAX_TEXT}
        hint={t("Необязательно. До 300 символов.")}
        inputStyle={styles.textArea}
      />

      {serverError ? (
        <View style={styles.errorNote}>
          <Ionicons name="alert-circle" size={18} color={colors.overdue} />
          <Text style={styles.errorNoteText}>{serverError}</Text>
        </View>
      ) : null}

      <Button title={t("Сохранить")} icon="checkmark" onPress={handleSave} disabled={saving} />
    </Screen>
  );
}

const styles = StyleSheet.create({
  centered: { flexGrow: 1, justifyContent: "center" },
  sectionTitle: { fontFamily: fonts.headingSemi, fontSize: 16, color: colors.text },

  // Анкета группы: какая группа (её не поменять)
  group: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    padding: 14,
    borderRadius: radius.m,
    backgroundColor: colors.white,
  },
  groupText: { flex: 1, gap: 3 },
  groupName: { fontFamily: fonts.semibold, fontSize: 15.5, color: colors.text },
  hint: { fontFamily: fonts.regular, fontSize: 13.5, lineHeight: 19, color: colors.textMuted },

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
