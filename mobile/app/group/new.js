// Экран «Новая группа»: выбор подписки, цена, день оплаты и число участников.
// Внизу — подсказка, сколько заплатит каждый и сколько получится сэкономить.
import { Ionicons } from "@expo/vector-icons";
import { LinearGradient } from "expo-linear-gradient";
import { router, useNavigation } from "expo-router";
import { useState } from "react";
import { StyleSheet, Text, View } from "react-native";

import { Button } from "../../components/Button";
import { Field } from "../../components/Field";
import { Screen } from "../../components/Screen";
import { ServicePicker } from "../../components/ServicePicker";
import { Stepper } from "../../components/Stepper";
import { api } from "../../lib/api";
import { useDialogs } from "../../lib/dialogs";
import { formatMoney, splitPrice } from "../../lib/format";
import { OTHER_SERVICE } from "../../lib/services";
import { colors, fonts, radius } from "../../lib/theme";
import { t } from "../../lib/i18n";

const MAX_PRICE = 1000000;
const NBSP = String.fromCharCode(160); // неразрывный пробел: в этом месте строка не переносится

export default function NewGroupScreen() {
  const { toast } = useDialogs();
  const navigation = useNavigation();

  const [choice, setChoice] = useState(null); // выбранный «чип»: "Netflix", …, "Другое"
  const [customService, setCustomService] = useState(""); // название сервиса для «Другое»
  const [name, setName] = useState(""); // название группы
  const [price, setPrice] = useState(""); // только цифры: "6000"
  // По умолчанию — сегодняшнее число: подписку обычно продлевают в тот же день месяца
  const [billingDay, setBillingDay] = useState(Math.min(new Date().getDate(), 28));
  const [maxMembers, setMaxMembers] = useState(OTHER_SERVICE.maxMembers);
  const [showErrors, setShowErrors] = useState(false); // ошибки видны после первого нажатия «Создать»
  const [serverError, setServerError] = useState(null);

  const isOther = choice === OTHER_SERVICE.name;
  const serviceName = isOther ? customService.trim() : choice || "";
  const priceNumber = Number(price);

  const errors = validate({ choice, serviceName, name, price: priceNumber });
  const hasErrors = Object.keys(errors).length > 0;

  function selectService(service) {
    setChoice(service.name);
    setMaxMembers(service.maxMembers);
  }

  async function handleCreate() {
    setShowErrors(true);
    setServerError(null);
    if (hasErrors) return;
    try {
      // Владельцем станете вы: сервер узнаёт, кто создаёт группу, по ключу входа
      const group = await api.createGroup({
        name: name.trim(),
        service_name: serviceName,
        total_price: priceNumber,
        billing_day: billingDay,
        max_members: maxMembers,
      });
      toast(t("Группа создана"));
      // Пока ждали сервер, человек мог уйти с этого экрана. Тогда никуда не переходим:
      // replace заменил бы уже другой экран (например, вкладки)
      if (navigation.isFocused()) router.replace(`/group/${group.id}`);
    } catch (e) {
      setServerError(e.message);
    }
  }

  return (
    <Screen>
      <Text style={styles.sectionTitle}>{t("Какую подписку делим?")}</Text>
      <ServicePicker selected={choice} onSelect={selectService} />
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

      <Text style={[styles.sectionTitle, styles.secondSection]}>{t("Детали группы")}</Text>
      <Field
        label={t("Название группы")}
        value={name}
        onChangeText={setName}
        maxLength={100}
        error={showErrors ? errors.name : null}
      />
      <Field
        label={t("Цена подписки в месяц, ₸")}
        value={groupDigits(price)}
        onChangeText={(text) => setPrice(cleanDigits(text))}
        keyboardType="number-pad"
        error={showErrors ? errors.price : null}
      />
      <Stepper
        label={t("Оплата до")}
        value={billingDay}
        onChange={setBillingDay}
        min={1}
        max={28}
        suffix={t("числа")}
        hint={t("Участники переводят долю до этого дня")}
      />
      <Stepper
        label={t("Участников по тарифу")}
        value={maxMembers}
        onChange={setMaxMembers}
        min={2}
        max={10}
        suffix={t("чел.")}
      />

      {/* Подсказку считаем только по правильной цене: не пустой и не больше лимита */}
      {!errors.price ? <SavingsCard price={priceNumber} members={maxMembers} /> : null}

      <Button title={t("Создать группу")} icon="checkmark-circle" onPress={handleCreate} />
      {showErrors && hasErrors ? <ErrorNote text={t("Проверьте поля выше")} /> : null}
      {serverError ? <ErrorNote text={serverError} /> : null}
      <Text style={styles.footnote}>{t("Участников добавите на следующем шаге")}</Text>
    </Screen>
  );
}

// Проверяет форму и возвращает тексты ошибок по полям. Пустой объект — всё верно.
function validate({ choice, serviceName, name, price }) {
  const errors = {};
  if (!choice) errors.service = t("Выберите подписку");
  else if (!serviceName) errors.service = t("Введите название сервиса");

  if (!name.trim()) errors.name = t("Введите название группы");
  else if (name.trim().length > 100) errors.name = t("Не длиннее 100 символов");

  if (!price) errors.price = t("Укажите цену подписки");
  else if (price > MAX_PRICE) errors.price = t("Не больше {amount}", { amount: formatMoney(MAX_PRICE) });

  return errors;
}

// Оставляет только цифры и убирает нули в начале: «06 000 ₸» → «6000»
function cleanDigits(text) {
  return text.replace(/\D/g, "").replace(/^0+/, "").slice(0, 7);
}

// «6000» → «6 000» — так в поле легче читать сумму
function groupDigits(digits) {
  return digits.replace(/\B(?=(\d{3})+(?!\d))/g, " ");
}

// Подсказка: сколько заплатит каждый, если группа соберётся полностью
function SavingsCard({ price, members }) {
  const share = Math.min(...splitPrice(price, members));
  const saving = t("{amount}{NBSP}в{NBSP}месяц", { amount: formatMoney(price - share), NBSP }); // «в месяц» не оторвётся от суммы
  return (
    <LinearGradient
      colors={[colors.sapphire, colors.violet]}
      start={{ x: 0, y: 0 }}
      end={{ x: 1, y: 1 }}
      style={styles.savings}
    >
      <View style={styles.people}>
        {Array.from({ length: members }, (_, i) => (
          <Ionicons
            key={i}
            name="person"
            size={16}
            color={i === 0 ? colors.mint : "rgba(255, 255, 255, 0.6)"}
          />
        ))}
      </View>
      <Text style={styles.savingsText}>
        {t("Если вас будет {count}, каждый заплатит около", { count: members })}
      </Text>
      <Text style={styles.savingsAmount}>{formatMoney(share)}</Text>
      <View style={styles.savingsPill}>
        <Ionicons name="sparkles" size={15} color={colors.midnight} />
        <Text style={styles.savingsPillText}>
          {t("Экономия на человека — {amount}", { amount: saving })}
        </Text>
      </View>
    </LinearGradient>
  );
}

function ErrorNote({ text }) {
  return (
    <View style={styles.errorNote}>
      <Ionicons name="alert-circle" size={18} color={colors.overdue} />
      <Text style={styles.errorNoteText}>{text}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  sectionTitle: { fontFamily: fonts.headingSemi, fontSize: 16, color: colors.text },
  secondSection: { marginTop: 8 },

  // Как текст ошибок под полями (components/Field.js): тёмно-красный читается лучше colors.overdue
  errorText: { marginTop: -6, fontFamily: fonts.regular, fontSize: 13, color: "#D63C3C" },

  savings: {
    borderRadius: radius.l,
    padding: 20,
    gap: 6,
    boxShadow: "0px 12px 28px rgba(57, 89, 191, 0.3)",
  },
  people: { flexDirection: "row", flexWrap: "wrap", gap: 4, marginBottom: 6 },
  savingsText: {
    fontFamily: fonts.medium,
    fontSize: 15,
    lineHeight: 21,
    color: "rgba(255, 255, 255, 0.85)",
  },
  savingsAmount: { fontFamily: fonts.heading, fontSize: 30, color: colors.white },
  savingsPill: {
    flexDirection: "row",
    alignItems: "center",
    alignSelf: "flex-start",
    gap: 6,
    marginTop: 8,
    paddingVertical: 7,
    paddingHorizontal: 12,
    borderRadius: radius.m, // на узком экране текст переносится — тогда это скруглённый прямоугольник
    backgroundColor: colors.mint,
  },
  savingsPillText: {
    flexShrink: 1,
    fontFamily: fonts.semibold,
    fontSize: 13,
    color: colors.midnight,
  },

  errorNote: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    marginTop: -4,
    paddingVertical: 10,
    paddingHorizontal: 14,
    borderRadius: radius.m,
    backgroundColor: "rgba(255, 107, 107, 0.12)",
  },
  // Тёмный текст на розовом фоне читается лучше красного — так же сделано на экране входа
  errorNoteText: { flex: 1, fontFamily: fonts.medium, fontSize: 14, lineHeight: 19, color: colors.text },
  footnote: {
    marginTop: -4,
    fontFamily: fonts.regular,
    fontSize: 13,
    lineHeight: 18,
    color: colors.textMuted,
    textAlign: "center",
  },
});
