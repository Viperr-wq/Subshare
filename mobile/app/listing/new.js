// Экран «Новая анкета» для «Поиска людей». Два вида анкет:
// «Есть группа — ищу участников» — анкета показывает вашу группу: подписку, долю новичка
// и свободные места; «Ищу группу» — вы хотите вступить в чью-нибудь группу.
// Телефон в анкете не показываем: с автором знакомятся в личном чате.
import { Ionicons } from "@expo/vector-icons";
import { router, useNavigation } from "expo-router";
import { useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";

import { Button } from "../../components/Button";
import { Field } from "../../components/Field";
import { Screen } from "../../components/Screen";
import { ServiceIcon } from "../../components/ServiceIcon";
import { ServicePicker } from "../../components/ServicePicker";
import { ErrorView, Loading } from "../../components/States";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { useDialogs } from "../../lib/dialogs";
import { formatMoney, splitPrice } from "../../lib/format";
import { t } from "../../lib/i18n";
import { groupsWithPlaces } from "../../lib/people";
import { OTHER_SERVICE } from "../../lib/services";
import { colors, fonts, radius } from "../../lib/theme";
import { useLoad } from "../../lib/useLoad";

const MAX_TEXT = 300; // длиннее текст анкеты сервер не примет (app/schemas.py)
// Как у выбранного «чипа» подписки (components/ServicePicker.js)
const LAVENDER_SOFT = "rgba(195, 206, 250, 0.3)";

// Виды анкет. Тексты переводятся при показе
const KINDS = [
  {
    value: "offer",
    icon: "people",
    title: "Есть группа — ищу участников",
    text: "В анкете будет ваша группа: подписка, доля новичка и свободные места.",
  },
  {
    value: "seek",
    icon: "search",
    title: "Ищу группу",
    text: "Владельцы групп увидят анкету и смогут пригласить вас к себе.",
  },
];

export default function NewListingScreen() {
  const { user } = useAuth();
  const { toast } = useDialogs();
  const navigation = useNavigation();
  // Мои группы и анкеты: у группы может быть только одна анкета
  const { data, error, loading, reload } = useLoad(async () => {
    const [groups, listings] = await Promise.all([api.getMyGroups(), api.getListings()]);
    return { groups, listings };
  }, [user?.id]);

  const [kind, setKind] = useState(null); // "offer" или "seek"
  const [groupId, setGroupId] = useState(null); // для «ищу участников»
  const [choice, setChoice] = useState(null); // для «ищу группу»: "Netflix", …, "Другое"
  const [customService, setCustomService] = useState(""); // название сервиса для «Другое»
  const [text, setText] = useState("");
  const [showErrors, setShowErrors] = useState(false); // ошибки видны после первого нажатия «Разместить»
  const [serverError, setServerError] = useState(null);
  const [saving, setSaving] = useState(false);

  if (!user) return null;
  if (!data && loading) return <Loading />;
  if (!data && error) return <ErrorView message={error} onRetry={reload} />;

  // Группы, для которых можно разместить анкету: вы владелец, есть места и анкеты ещё нет
  const withPlaces = groupsWithPlaces(data.groups, user.id);
  const listed = new Set(data.listings.filter((l) => l.mine && l.group_id).map((l) => l.group_id));
  const groups = withPlaces.filter((g) => !listed.has(g.id));
  // Подходит одна группа — она и выбрана
  const selectedGroupId = groups.some((g) => g.id === groupId)
    ? groupId
    : groups.length === 1
      ? groups[0].id
      : null;

  const isOther = choice === OTHER_SERVICE.name;
  const serviceName = isOther ? customService.trim() : choice || "";

  const errors = {};
  if (!kind) errors.kind = t("Выберите вид анкеты");
  if (kind === "offer" && !selectedGroupId) errors.group = t("Выберите группу");
  if (kind === "seek" && !serviceName) {
    errors.service = isOther ? t("Введите название сервиса") : t("Выберите подписку");
  }

  async function handleSave() {
    setShowErrors(true);
    setServerError(null);
    if (Object.keys(errors).length > 0 || saving) return;
    setSaving(true);
    try {
      await api.createListing(
        kind === "offer"
          ? { kind, group_id: selectedGroupId, text: text.trim() }
          : { kind, service_name: serviceName, text: text.trim() }
      );
      toast(t("Анкета размещена"));
      // Пока ждали сервер, человек мог уйти с этого экрана — тогда никуда не переходим
      if (navigation.isFocused()) {
        if (router.canGoBack()) router.back();
        else router.replace("/search");
      }
    } catch (e) {
      setServerError(e.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <Screen>
      <Text style={styles.sectionTitle}>{t("Что вы ищете?")}</Text>
      {KINDS.map((item) => (
        <KindCard key={item.value} item={item} selected={kind === item.value} onPress={() => setKind(item.value)} />
      ))}
      {showErrors && errors.kind ? <Text style={styles.errorText}>{errors.kind}</Text> : null}

      {kind === "offer" ? (
        <>
          <Text style={[styles.sectionTitle, styles.secondSection]}>{t("Какую группу показать?")}</Text>
          {groups.length > 0 ? (
            groups.map((group) => (
              <GroupOption
                key={group.id}
                group={group}
                selected={group.id === selectedGroupId}
                onPress={() => setGroupId(group.id)}
              />
            ))
          ) : (
            <View style={styles.noGroups}>
              <Text style={styles.noGroupsText}>
                {withPlaces.length > 0
                  ? t("У всех ваших групп со свободными местами уже есть анкеты — они во вкладке «Поиск».")
                  : t("Нужна ваша группа, в которой есть свободные места. Создайте её — и возвращайтесь сюда.")}
              </Text>
              {withPlaces.length === 0 ? (
                <Button
                  title={t("Создать группу")}
                  icon="add"
                  variant="secondary"
                  small
                  onPress={() => router.push("/group/new")}
                />
              ) : null}
            </View>
          )}
          {showErrors && errors.group && groups.length > 0 ? (
            <Text style={styles.errorText}>{errors.group}</Text>
          ) : null}
        </>
      ) : null}

      {kind === "seek" ? (
        <>
          <Text style={[styles.sectionTitle, styles.secondSection]}>{t("Какую подписку хотите разделить?")}</Text>
          <ServicePicker selected={choice} onSelect={(service) => setChoice(service.name)} />
          {showErrors && !choice ? <Text style={styles.errorText}>{errors.service}</Text> : null}
          {isOther ? (
            <Field
              label={t("Название сервиса")}
              value={customService}
              onChangeText={setCustomService}
              maxLength={100}
              error={showErrors ? errors.service : null}
            />
          ) : null}
        </>
      ) : null}

      {kind ? (
        <>
          <Field
            label={kind === "offer" ? t("Пара слов о группе") : t("Пара слов о себе")}
            value={text}
            onChangeText={setText}
            multiline
            maxLength={MAX_TEXT}
            hint={t("Необязательно. До 300 символов.")}
            inputStyle={styles.textArea}
          />
          <View style={styles.privacy}>
            <Ionicons name="lock-closed-outline" size={16} color={colors.textMuted} />
            <Text style={styles.privacyText}>
              {t("Телефон в анкете не показываем: с вами свяжутся в личном чате SubShare.")}
            </Text>
          </View>
        </>
      ) : null}

      {serverError ? (
        <View style={styles.errorNote}>
          <Ionicons name="alert-circle" size={18} color={colors.overdue} />
          <Text style={styles.errorNoteText}>{serverError}</Text>
        </View>
      ) : null}

      <Button title={t("Разместить")} icon="checkmark" onPress={handleSave} disabled={saving} />
    </Screen>
  );
}

// Вид анкеты: значок, название и пояснение. Выбранный — с синей рамкой
function KindCard({ item, selected, onPress }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="radio"
      accessibilityState={{ checked: selected }}
      style={({ pressed, hovered }) => [
        styles.option,
        hovered && styles.optionHovered,
        selected && styles.optionSelected,
        pressed && styles.optionPressed,
      ]}
    >
      <View style={[styles.kindIcon, selected && styles.kindIconSelected]}>
        <Ionicons name={item.icon} size={22} color={selected ? colors.white : colors.sapphire} />
      </View>
      <View style={styles.optionText}>
        <Text style={[styles.optionTitle, selected && styles.optionTitleSelected]}>{t(item.title)}</Text>
        <Text style={styles.optionHint}>{t(item.text)}</Text>
      </View>
      <Ionicons
        name={selected ? "radio-button-on" : "radio-button-off"}
        size={22}
        color={selected ? colors.sapphire : colors.lavender}
      />
    </Pressable>
  );
}

// Группа для анкеты «ищу участников»: подписка, доля новичка и свободные места
function GroupOption({ group, selected, onPress }) {
  const count = group.members.length;
  const share = splitPrice(group.total_price, count + 1)[count]; // новичок встанет последним
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="radio"
      accessibilityState={{ checked: selected }}
      style={({ pressed, hovered }) => [
        styles.option,
        hovered && styles.optionHovered,
        selected && styles.optionSelected,
        pressed && styles.optionPressed,
      ]}
    >
      <ServiceIcon serviceName={group.service_name} size={40} />
      <View style={styles.optionText}>
        <Text style={[styles.optionTitle, selected && styles.optionTitleSelected]} numberOfLines={1}>
          {group.name}
        </Text>
        <Text style={styles.optionHint}>
          {t("Доля новичка: {amount} в месяц", { amount: formatMoney(share) })}
          {" · "}
          {t("Свободно мест: {free} из {max}", { free: group.max_members - count, max: group.max_members })}
        </Text>
      </View>
      <Ionicons
        name={selected ? "radio-button-on" : "radio-button-off"}
        size={22}
        color={selected ? colors.sapphire : colors.lavender}
      />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  sectionTitle: { fontFamily: fonts.headingSemi, fontSize: 16, color: colors.text },
  secondSection: { marginTop: 8 },
  // Как текст ошибок под полями (components/Field.js)
  errorText: { marginTop: -6, fontFamily: fonts.regular, fontSize: 13, color: "#D63C3C" },

  option: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    padding: 14,
    borderRadius: radius.m,
    borderWidth: 1.5,
    borderColor: colors.border,
    backgroundColor: colors.white,
  },
  optionHovered: { borderColor: colors.lavender },
  optionSelected: { borderColor: colors.sapphire, backgroundColor: LAVENDER_SOFT },
  optionPressed: { opacity: 0.8, transform: [{ scale: 0.99 }] },
  optionText: { flex: 1, gap: 3 },
  optionTitle: { fontFamily: fonts.semibold, fontSize: 15.5, color: colors.text },
  optionTitleSelected: { color: colors.sapphire },
  optionHint: { fontFamily: fonts.regular, fontSize: 13.5, lineHeight: 19, color: colors.textMuted },
  kindIcon: {
    width: 42,
    height: 42,
    borderRadius: 21,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: LAVENDER_SOFT,
  },
  kindIconSelected: { backgroundColor: colors.sapphire },

  noGroups: { gap: 12, padding: 14, borderRadius: radius.m, backgroundColor: colors.white },
  noGroupsText: { fontFamily: fonts.regular, fontSize: 14.5, lineHeight: 20, color: colors.text },

  textArea: { minHeight: 110, paddingTop: 14, paddingBottom: 14, textAlignVertical: "top" },
  privacy: { flexDirection: "row", alignItems: "center", gap: 8, marginTop: -4 },
  privacyText: { flex: 1, fontFamily: fonts.regular, fontSize: 13, lineHeight: 18, color: colors.textMuted },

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
