// Вкладка «Поиск»: анкеты людей, с которыми можно разделить подписку. Два вида анкет:
// «Ищет участников» — у автора есть группа со свободными местами (видно долю новичка),
// «Ищет группу» — автор хочет вступить в чью-нибудь группу. Телефонов в анкетах нет:
// знакомятся в личном чате (app/chat/[userId].js), а владелец группы может сразу
// пригласить автора анкеты к себе.
import { Ionicons } from "@expo/vector-icons";
import { router } from "expo-router";
import { useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";

import { Button } from "../../components/Button";
import { Card } from "../../components/Card";
import { Rating } from "../../components/Rating";
import { Screen } from "../../components/Screen";
import { ServiceIcon } from "../../components/ServiceIcon";
import { EmptyState, ErrorView, Loading } from "../../components/States";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { useDialogs } from "../../lib/dialogs";
import { dayLabel, formatMoney } from "../../lib/format";
import { t } from "../../lib/i18n";
import { groupsWithPlaces, inviteToMyGroup, sendReport } from "../../lib/people";
import { colors, fonts, radius } from "../../lib/theme";
import { useLoad } from "../../lib/useLoad";

// Какие анкеты показать. Тексты переводятся при показе
const FILTERS = [
  { value: "all", label: "Все" },
  { value: "offer", label: "Ищут участников" },
  { value: "seek", label: "Ищут группу" },
];

export default function SearchScreen() {
  const { user } = useAuth();
  const dialogs = useDialogs();
  // Мои группы нужны, чтобы знать, есть ли куда пригласить автора анкеты
  const { data, error, loading, reload } = useLoad(async () => {
    const [listings, groups] = await Promise.all([api.getListings(), api.getMyGroups()]);
    return { listings, groups };
  }, [user?.id]);
  const [filter, setFilter] = useState("all");
  const [refreshing, setRefreshing] = useState(false);

  async function refresh() {
    setRefreshing(true);
    await reload();
    setRefreshing(false);
  }

  if (!user) return null;
  if (!data && loading) return <Loading />;
  if (!data && error) return <ErrorView message={error} onRetry={reload} />;

  const mine = data.listings.filter((listing) => listing.mine);
  const others = data.listings.filter(
    (listing) => !listing.mine && (filter === "all" || listing.kind === filter)
  );
  const openGroups = groupsWithPlaces(data.groups, user.id);

  async function remove(listing) {
    const ok = await dialogs.confirm({
      title: t("Удалить анкету?"),
      message: t("Её больше никто не увидит."),
      confirmText: t("Удалить"),
      danger: true,
    });
    if (!ok) return;
    try {
      await api.deleteListing(listing.id);
      dialogs.toast(t("Анкета удалена"));
      reload();
    } catch (e) {
      dialogs.toast(e.message);
    }
  }

  // Пригласить автора анкеты «ищу группу» к себе: приглашение появится в личном чате
  async function invite(listing) {
    const person = { id: listing.user_id, name: listing.user_name };
    if (await inviteToMyGroup(dialogs, person, openGroups)) router.push(`/chat/${listing.user_id}`);
  }

  return (
    <Screen safeTop refreshing={refreshing} onRefresh={refresh}>
      <View style={styles.header}>
        <Text style={styles.title}>{t("Поиск")}</Text>
        <Text style={styles.subtitle}>{t("Люди, с которыми можно разделить подписку")}</Text>
      </View>

      {/* Анкеты уже есть, но обновить их не получилось (например, пропала сеть) */}
      {error ? (
        <View style={styles.reloadError}>
          <Ionicons name="cloud-offline-outline" size={18} color={colors.overdue} />
          <Text style={styles.reloadErrorText}>{t("Не получилось обновить.")} {error}</Text>
        </View>
      ) : null}

      <Button title={t("Разместить анкету")} icon="add" onPress={() => router.push("/listing/new")} />

      {mine.length > 0 ? (
        <>
          <Text style={styles.sectionTitle}>{t("Мои анкеты")}</Text>
          {mine.map((listing) => (
            <ListingCard
              key={listing.id}
              listing={listing}
              onEdit={() => router.push(`/listing/${listing.id}`)}
              onDelete={() => remove(listing)}
            />
          ))}
        </>
      ) : null}

      <Text style={styles.sectionTitle}>{t("Анкеты")}</Text>
      <View style={styles.filters}>
        {FILTERS.map((item) => {
          const selected = filter === item.value;
          return (
            <Pressable
              key={item.value}
              onPress={() => setFilter(item.value)}
              accessibilityRole="button"
              accessibilityState={{ selected }}
              style={({ pressed }) => [styles.filter, selected && styles.filterSelected, pressed && styles.pressed]}
            >
              <Text style={[styles.filterText, selected && styles.filterTextSelected]}>{t(item.label)}</Text>
            </Pressable>
          );
        })}
      </View>

      {others.length === 0 ? (
        <Card>
          <EmptyState
            icon="people-outline"
            title={t("Анкет пока нет")}
            text={t("Разместите свою — её увидят все, кто ищет, с кем разделить подписку.")}
          />
        </Card>
      ) : (
        others.map((listing) => (
          <ListingCard
            key={listing.id}
            listing={listing}
            onWrite={() => router.push(`/chat/${listing.user_id}`)}
            onInvite={listing.kind === "seek" && openGroups.length > 0 ? () => invite(listing) : null}
            onReport={() => sendReport(dialogs, listing.user_id, listing.id)}
          />
        ))
      )}
    </Screen>
  );
}

// Анкета. Чужая — с кнопками «Написать», «Пригласить» (у анкеты «ищу группу», если у вас
// есть группа со свободными местами) и флажком «Пожаловаться»; своя — с кнопками «Изменить» и «Удалить»
function ListingCard({ listing, onWrite, onInvite, onReport, onEdit, onDelete }) {
  const group = listing.group;
  const free = group ? group.max_members - group.members_count : 0;
  return (
    <Card style={styles.card}>
      <View style={styles.cardHead}>
        <ServiceIcon serviceName={listing.service_name} size={44} />
        <View style={styles.cardTitle}>
          <Text style={styles.service} numberOfLines={1}>
            {t(listing.service_name)}
          </Text>
          <Text style={[styles.kind, listing.kind === "offer" ? styles.kindOffer : styles.kindSeek]}>
            {listing.kind === "offer" ? t("Ищет участников") : t("Ищет группу")}
          </Text>
        </View>
        {onReport ? (
          <Pressable
            onPress={onReport}
            hitSlop={10}
            accessibilityRole="button"
            accessibilityLabel={t("Пожаловаться")}
            style={({ pressed }) => pressed && styles.pressed}
          >
            <Ionicons name="flag-outline" size={18} color={colors.textMuted} />
          </Pressable>
        ) : null}
      </View>

      {/* Имя — шрифтом Onest: в Unbounded нет казахских букв */}
      <View style={styles.author}>
        <Text style={styles.authorName} numberOfLines={1}>
          {listing.mine ? t("Ваша анкета") : listing.user_name}
        </Text>
        <Rating rating={listing.rating} count={listing.ratings_count} />
      </View>

      {listing.text ? <Text style={styles.text}>{listing.text}</Text> : null}

      {group ? (
        <View style={styles.groupBox}>
          <Text style={styles.share}>
            {formatMoney(group.share)} <Text style={styles.per}>{t("в месяц")}</Text>
          </Text>
          <Text style={styles.groupLine}>
            {t("Свободно мест: {free} из {max}", { free, max: group.max_members })}
            {" · "}
            {t("оплата до {day}-го числа", { day: group.billing_day })}
          </Text>
        </View>
      ) : null}
      {listing.mine && group && free === 0 ? (
        <Text style={styles.note}>{t("Мест в группе нет — анкету сейчас видите только вы.")}</Text>
      ) : null}

      <View style={styles.footer}>
        <Text style={styles.date}>{dayLabel(listing.created_at)}</Text>
        <View style={styles.actions}>
          {onInvite ? (
            <Button title={t("Пригласить")} icon="person-add-outline" variant="secondary" small onPress={onInvite} />
          ) : null}
          {onWrite ? <Button title={t("Написать")} icon="chatbubble-outline" small onPress={onWrite} /> : null}
          {onEdit ? (
            <Button title={t("Изменить")} icon="create-outline" variant="secondary" small onPress={onEdit} />
          ) : null}
          {onDelete ? (
            <Button title={t("Удалить")} icon="trash-outline" variant="danger" small onPress={onDelete} />
          ) : null}
        </View>
      </View>
    </Card>
  );
}

const styles = StyleSheet.create({
  header: { gap: 4 },
  title: { fontFamily: fonts.heading, fontSize: 26, color: colors.text },
  subtitle: { fontFamily: fonts.regular, fontSize: 15, color: colors.textMuted },
  sectionTitle: { marginTop: 4, fontFamily: fonts.headingSemi, fontSize: 16, color: colors.text },
  pressed: { opacity: 0.75 },

  reloadError: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    padding: 12,
    borderRadius: radius.m,
    backgroundColor: "rgba(255, 107, 107, 0.12)",
  },
  reloadErrorText: { flex: 1, fontFamily: fonts.regular, fontSize: 13.5, lineHeight: 19, color: colors.text },

  // Фильтр: «Все», «Ищут участников», «Ищут группу»
  filters: { flexDirection: "row", flexWrap: "wrap", gap: 8, marginTop: -4 },
  filter: {
    paddingVertical: 8,
    paddingHorizontal: 14,
    borderRadius: radius.round,
    borderWidth: 1.5,
    borderColor: colors.border,
    backgroundColor: colors.white,
  },
  filterSelected: { borderColor: colors.sapphire, backgroundColor: "#E1E7FB" },
  filterText: { fontFamily: fonts.medium, fontSize: 14, color: colors.text },
  filterTextSelected: { fontFamily: fonts.semibold, color: colors.sapphire },

  // Анкета
  card: { gap: 12 },
  cardHead: { flexDirection: "row", alignItems: "center", gap: 12 },
  cardTitle: { flex: 1, gap: 4 },
  service: { fontFamily: fonts.semibold, fontSize: 17, color: colors.text },
  kind: {
    alignSelf: "flex-start",
    paddingVertical: 3,
    paddingHorizontal: 9,
    borderRadius: radius.round,
    overflow: "hidden",
    fontFamily: fonts.semibold,
    fontSize: 12,
  },
  kindOffer: { backgroundColor: "rgba(53, 218, 185, 0.18)", color: "#16866F" },
  kindSeek: { backgroundColor: "rgba(157, 112, 252, 0.16)", color: "#6B43C9" },
  author: { gap: 3 },
  authorName: { fontFamily: fonts.semibold, fontSize: 15, color: colors.text },
  text: { fontFamily: fonts.regular, fontSize: 15, lineHeight: 21, color: colors.text },
  groupBox: { gap: 2, padding: 12, borderRadius: radius.m, backgroundColor: colors.cloud },
  share: { fontFamily: fonts.bold, fontSize: 18, color: colors.text },
  per: { fontFamily: fonts.medium, fontSize: 14, color: colors.textMuted },
  groupLine: { fontFamily: fonts.regular, fontSize: 13.5, color: colors.textMuted },
  note: { fontFamily: fonts.regular, fontSize: 13.5, lineHeight: 19, color: colors.textMuted },
  footer: { flexDirection: "row", alignItems: "center", flexWrap: "wrap", gap: 10 },
  date: { flex: 1, minWidth: 70, fontFamily: fonts.regular, fontSize: 13, color: colors.textMuted },
  actions: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
});
