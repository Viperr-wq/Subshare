"""
Схемы — описание того, какие данные API принимает и возвращает (в формате JSON).

Модели (models.py) описывают таблицы в базе, а схемы — «форму» запросов и ответов.
Pydantic автоматически проверяет входящие данные: если, например, цена
отрицательная или телефон в неверном формате, API сразу вернёт понятную ошибку.
"""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Казахстанский номер: +7 и 10 цифр. Именно [0-9], а не \d: \d пропускает и «экзотические»
# цифры (например, полноширинные ０-９), и тогда один номер мог бы записаться двумя способами.
PHONE_PATTERN = r"^\+7[0-9]{10}$"

# Почта: что-то@что-то.домен. Подробнее не проверяем: настоящая ли она, покажет код из письма
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
EMAIL_CODE_PATTERN = r"^[0-9]{6}$"

# Верхняя граница цены подписки — защита от лишних нулей при вводе
MAX_PRICE = 10_000_000

# Входные данные: пробелы по краям текста убираем, поэтому имя из одних пробелов не пройдёт
STRIP = ConfigDict(str_strip_whitespace=True)

# ---------- Пользователи ----------


class InviteIn(BaseModel):
    """Добавить друга в группу по имени и номеру. Аккаунт друг получит, когда сам войдёт."""

    model_config = STRIP

    name: str = Field(min_length=1, max_length=100, examples=[" "])
    phone: str = Field(pattern=PHONE_PATTERN, examples=[" "])


class LoginIn(BaseModel):
    """Вход по паролю — только для демо-пользователей из seed.py."""

    phone: str = Field(pattern=PHONE_PATTERN, examples=["+77010000001"])
    password: str = Field(min_length=1, max_length=128, examples=["demo2026"])


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    phone: str
    email: str | None = Field(default=None, description="Почта — если человек регистрировался по почте")
    language: str = Field(description="Язык уведомлений: ru, kk или en")


class UserUpdate(BaseModel):
    """Изменение профиля: передаются только нужные поля."""

    model_config = STRIP

    name: str | None = Field(default=None, min_length=1, max_length=100, examples=["Аружан"])
    language: Literal["ru", "kk", "en"] | None = Field(default=None, examples=["kk"])


class AuthOut(BaseModel):
    """Ответ на вход."""

    token: str = Field(description="Ключ входа: заголовок Authorization: Bearer <ключ>")
    user: UserOut


# Вход по почте. Пробелы по краям убираем во всех полях (и в пароле — одинаково
# при регистрации и при входе)


class EmailRegisterIn(BaseModel):
    """Регистрация по почте. Аккаунт появится, когда человек введёт код из письма."""

    model_config = STRIP

    name: str = Field(min_length=1, max_length=100, examples=["Аружан"])
    email: str = Field(max_length=254, pattern=EMAIL_PATTERN, examples=["aruzhan@example.com"])
    phone: str = Field(pattern=PHONE_PATTERN, examples=["+77011234567"])
    password: str = Field(min_length=8, max_length=128, description="Не короче 8 символов")


class EmailCodeIn(BaseModel):
    model_config = STRIP

    email: str = Field(max_length=254, pattern=EMAIL_PATTERN, examples=["aruzhan@example.com"])
    code: str = Field(pattern=EMAIL_CODE_PATTERN, examples=["123456"])


class EmailLoginIn(BaseModel):
    model_config = STRIP

    email: str = Field(max_length=254, pattern=EMAIL_PATTERN, examples=["aruzhan@example.com"])
    password: str = Field(min_length=1, max_length=128)


class EmailIn(BaseModel):
    model_config = STRIP

    email: str = Field(max_length=254, pattern=EMAIL_PATTERN, examples=["aruzhan@example.com"])


class PasswordResetIn(BaseModel):
    model_config = STRIP

    email: str = Field(max_length=254, pattern=EMAIL_PATTERN, examples=["aruzhan@example.com"])
    code: str = Field(pattern=EMAIL_CODE_PATTERN, examples=["123456"])
    password: str = Field(min_length=8, max_length=128, description="Новый пароль, не короче 8 символов")


class EmailCodeOut(BaseModel):
    """Письмо с кодом отправлено."""

    expires_in: int = Field(description="Сколько секунд действует код")


class TelegramLoginOut(BaseModel):
    code: str = Field(description="Секретный код этого входа: с ним приложение потом получит ключ")
    url: str = Field(description="Ссылка на бота — её открывает приложение")
    expires_in: int = Field(description="Сколько секунд действует код")


class TelegramCheckIn(BaseModel):
    """Вход через Telegram: секретный код входа и 6 цифр, которые прислал бот."""

    code: str = Field(min_length=1, max_length=100)
    pin: str = Field(pattern=r"^[0-9]{6}$", examples=["123456"])


# ---------- Команда SubShare ----------


class ClientOut(BaseModel):
    """Аккаунт в списке для команды."""

    name: str
    phone: str
    email: str | None
    language: str
    groups: int = Field(description="В скольких группах состоит")


class StatsOut(BaseModel):
    """Статистика для команды SubShare (страница admin.html на сайте)."""

    accounts: int = Field(description="Аккаунтов: людей, которые сами входили в SubShare")
    invited: int = Field(description="Добавлены в группу по номеру, но ещё ни разу не входили")
    groups: int = Field(description="Групп подписок")
    clients: list[ClientOut] = Field(description="Аккаунты, новые сверху")


class AppPaymentOut(BaseModel):
    """Оплата приложения в списке для команды: её нужно найти в Kaspi и подтвердить."""

    id: int
    user_name: str
    phone: str
    email: str | None
    amount: int = Field(description="Сколько перевёл, ₸")
    status: str = Field(
        description="sent — ждёт проверки, paid — команда подтвердила, rejected — перевод не нашли"
    )
    paid_until: date = Field(description="До какого дня оплачено")
    created_at: datetime = Field(description="Когда человек отметил перевод (время UTC)")


class AppPaymentsOut(BaseModel):
    """Оплаты приложения для Android — страница admin.html."""

    paid_count: int = Field(description="Сколько оплат подтверждено")
    paid_total: int = Field(description="Сколько всего получено, ₸")
    payers: int = Field(description="Сколько разных людей заплатили")
    waiting: int = Field(description="Сколько переводов ждут проверки")
    payments: list[AppPaymentOut] = Field(description="Все оплаты, новые сверху")


# ---------- Группы ----------


class GroupCreate(BaseModel):
    """Новая группа. Владельцем становится тот, кто её создаёт: его узнаём по ключу входа."""

    model_config = STRIP

    name: str = Field(min_length=1, max_length=100, examples=["Netflix с друзьями"])
    service_name: str = Field(min_length=1, max_length=100, examples=["Netflix"])
    total_price: int = Field(
        gt=0, le=MAX_PRICE, description="Цена подписки в месяц, ₸", examples=[6000]
    )
    billing_day: int = Field(
        ge=1, le=28, description="До какого числа месяца нужно заплатить", examples=[5]
    )
    max_members: int = Field(
        ge=2, le=10, description="Максимум участников по тарифу", examples=[4]
    )


class GroupUpdate(BaseModel):
    """
    Изменение группы. Передаются только те поля, которые нужно поменять, —
    остальные останутся прежними. Владельца группы (owner_id) и валюту менять нельзя.
    """

    model_config = STRIP

    name: str | None = Field(default=None, min_length=1, max_length=100, examples=["Netflix с семьёй"])
    service_name: str | None = Field(default=None, min_length=1, max_length=100, examples=["Netflix"])
    total_price: int | None = Field(
        default=None, gt=0, le=MAX_PRICE, description="Цена подписки в месяц, ₸", examples=[8000]
    )
    billing_day: int | None = Field(
        default=None, ge=1, le=28, description="До какого числа месяца нужно заплатить", examples=[10]
    )
    max_members: int | None = Field(
        default=None, ge=2, le=10, description="Максимум участников по тарифу", examples=[6]
    )


class MemberShare(BaseModel):
    user_id: int
    name: str
    is_owner: bool
    share: int = Field(description="Доля участника в месяц, ₸")
    rating: float | None = Field(
        description="Средняя оценка участника от 1 до 5 звёзд. None — его ещё никто не оценил"
    )
    ratings_count: int = Field(description="Сколько человек его оценили")
    my_stars: int | None = Field(
        description="Сколько звёзд ему поставили вы. None — вы его ещё не оценивали"
    )


class GroupOut(BaseModel):
    id: int
    name: str
    service_name: str
    total_price: int
    currency: str
    billing_day: int
    max_members: int
    owner_id: int
    members_count: int
    members: list[MemberShare]
    unread_messages: int = Field(description="Новых сообщений в чате группы: вы их ещё не видели")


class InviteLinkOut(BaseModel):
    """Ссылка-приглашение в группу: владелец отправляет её в общий чат."""

    code: str = Field(description="Код приглашения")
    url: str = Field(description="Ссылка: открывает веб-версию приложения на экране приглашения")


class InvitationOut(BaseModel):
    """Что видит человек, открывший ссылку-приглашение, — ещё до входа."""

    group_name: str
    service_name: str
    owner_name: str = Field(description="Кто приглашает — владелец группы")
    total_price: int = Field(description="Цена подписки в месяц, ₸")
    share: int = Field(description="Доля нового участника в месяц, ₸")
    billing_day: int = Field(description="До какого числа месяца нужно платить")
    members_count: int
    max_members: int


# ---------- Чат группы ----------


class MessageIn(BaseModel):
    model_config = STRIP

    text: str = Field(min_length=1, max_length=1000, examples=["Всем привет!"])
    reply_to_id: int | None = Field(default=None, description="Ответ на сообщение этого же чата (его id)")


class MessageEdit(BaseModel):
    """Новый текст своего сообщения."""

    model_config = STRIP

    text: str = Field(min_length=1, max_length=1000, examples=["Всем привет! Счета уже выставлены"])


class ReplyOut(BaseModel):
    """Цитата в ответе: на какое сообщение отвечают."""

    id: int
    user_id: int = Field(description="Кто написал исходное сообщение")
    user_name: str
    text: str = Field(description="Начало исходного сообщения (до 200 символов)")
    invite: bool = Field(default=False, description="Исходное — приглашение в группу (только в личном чате)")


class MessageOut(BaseModel):
    id: int
    user_id: int = Field(description="Кто написал")
    user_name: str = Field(description="Имя автора")
    text: str
    created_at: datetime = Field(description="Когда написано (время UTC)")
    edited: bool = Field(description="Автор изменил текст после отправки — в чате видна пометка «изменено»")
    reply_to_id: int | None = Field(default=None, description="Это ответ на сообщение с этим id")
    reply_to: ReplyOut | None = Field(
        default=None, description="Цитата. None при заданном reply_to_id — исходное сообщение удалили"
    )


class MessagesOut(BaseModel):
    messages: list[MessageOut] = Field(description="Сообщения — от старых к новым")
    has_more: bool = Field(description="Есть ли сообщения ещё раньше: их отдаст запрос с before")
    pinned: MessageOut | None = Field(default=None, description="Закреплённое сообщение (видно вверху чата)")


# ---------- Оценки ----------


class RatingIn(BaseModel):
    stars: int = Field(ge=1, le=5, description="Сколько звёзд: от 1 до 5", examples=[5])


class RatingOut(BaseModel):
    """Мой рейтинг: средняя оценка от участников моих групп."""

    rating: float | None = Field(description="Средняя оценка от 1 до 5. None — вас ещё никто не оценил")
    ratings_count: int = Field(description="Сколько человек вас оценили")


# ---------- Поиск людей ----------


class ListingIn(BaseModel):
    """
    Новая анкета. offer — «Есть группа — ищу участников»: нужна своя группа (group_id).
    seek — «Ищу группу»: нужен сервис (service_name).
    """

    model_config = STRIP

    kind: Literal["offer", "seek"]
    service_name: str = Field(
        default="", max_length=100, description="Сервис — для анкеты «ищу группу»", examples=["Spotify"]
    )
    group_id: int | None = Field(default=None, description="Своя группа — для анкеты «ищу участников»")
    text: str = Field(
        default="", max_length=300, description="Пара слов от автора", examples=["Плачу вовремя, ищу место надолго"]
    )


class ListingUpdate(BaseModel):
    """Изменение своей анкеты: передаются только поля, которые нужно поменять."""

    model_config = STRIP

    service_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="Сервис — только у анкеты «ищу группу»",
        examples=["Spotify"],
    )
    text: str | None = Field(default=None, max_length=300, description="Пара слов от автора")


class ListingOut(BaseModel):
    id: int
    kind: Literal["offer", "seek"]
    service_name: str
    text: str
    created_at: datetime = Field(description="Когда размещена (время UTC)")
    mine: bool = Field(description="Это анкета того, кто спрашивает")
    user_id: int = Field(description="Автор анкеты")
    user_name: str
    rating: float | None = Field(description="Средняя оценка автора от 1 до 5. None — его ещё не оценивали")
    ratings_count: int = Field(description="Сколько человек оценили автора")
    group_id: int | None = Field(description="Группа автора — у анкеты «ищу участников»")
    group: InvitationOut | None = Field(description="Что за группа: цена, доля новичка, свободные места")


class ReportIn(BaseModel):
    user_id: int = Field(description="На кого жалоба")
    listing_id: int | None = Field(default=None, description="На какую анкету, если жалоба на анкету")
    reason: Literal["fraud", "spam", "rude", "other"] = Field(
        description="fraud — мошенничество, spam — спам или реклама, rude — грубость, other — другое"
    )


class ReportOut(BaseModel):
    """Жалоба — для команды SubShare (admin.html)."""

    id: int
    from_name: str = Field(description="Кто пожаловался")
    user_id: int = Field(description="На кого")
    user_name: str
    user_phone: str | None
    reason: str = Field(description="fraud, spam, rude или other")
    details: str = Field(description="Текст анкеты или последние сообщения — копия на момент жалобы")
    listing_id: int | None = Field(description="Анкета, на которую жаловались, — если её ещё не удалили")
    resolved: bool = Field(description="Команда уже разобралась")
    created_at: datetime


# ---------- Личные чаты ----------


class ChatUserOut(BaseModel):
    """Собеседник в личном чате. Его телефон не показываем."""

    id: int
    name: str
    rating: float | None = Field(description="Средняя оценка от 1 до 5. None — ещё не оценивали")
    ratings_count: int


class DirectMessageOut(BaseModel):
    id: int
    from_me: bool = Field(description="Сообщение написал тот, кто спрашивает")
    text: str = Field(description="Текст. У приглашения в группу — пусто")
    created_at: datetime = Field(description="Когда написано (время UTC)")
    edited: bool = Field(description="Автор изменил текст после отправки")
    reply_to_id: int | None = Field(default=None, description="Это ответ на сообщение с этим id")
    reply_to: ReplyOut | None = Field(
        default=None, description="Цитата. None при заданном reply_to_id — исходное сообщение удалили"
    )
    invite_group_id: int | None = Field(description="Приглашение в эту группу; у обычного сообщения — None")
    invitation: InvitationOut | None = Field(
        description="Что за группа. У приглашения None — группу удалили, приглашение не действует"
    )
    joined: bool = Field(description="Приглашённый уже в этой группе")


class ChatOut(BaseModel):
    """Переписка с одним человеком."""

    user: ChatUserOut
    messages: list[DirectMessageOut] = Field(description="Сообщения — от старых к новым")
    has_more: bool = Field(description="Есть ли сообщения ещё раньше: их отдаст запрос с before")
    blocked_by_me: bool = Field(description="Вы заблокировали этого человека")
    can_write: bool = Field(description="Писать можно: никто из двоих не заблокировал другого")
    pinned: DirectMessageOut | None = Field(default=None, description="Закреплённое сообщение (видно вверху)")


class ChatPreviewOut(BaseModel):
    """Строка в списке личных чатов."""

    user_id: int = Field(description="Собеседник")
    user_name: str
    last_text: str = Field(description="Последнее сообщение. У приглашения в группу — пусто")
    last_is_invite: bool
    last_from_me: bool
    last_at: datetime = Field(description="Когда написано последнее сообщение (время UTC)")
    unread: int = Field(description="Сколько новых сообщений от этого человека")
    blocked_by_me: bool


class UnreadOut(BaseModel):
    count: int = Field(description="Сколько всего новых личных сообщений")


class ChatInviteIn(BaseModel):
    group_id: int = Field(description="В какую свою группу пригласить")


class ChatByPhoneIn(BaseModel):
    """Первое сообщение человеку по его номеру телефона — переписку можно начать и без анкеты."""

    model_config = STRIP

    phone: str = Field(pattern=PHONE_PATTERN, examples=[" "])
    text: str = Field(min_length=1, max_length=1000, examples=["Привет!"])


# ---------- Платежи ----------


class PaymentOut(BaseModel):
    id: int
    group_id: int
    service_name: str
    user_id: int
    user_name: str
    period: str
    amount: int
    due_date: date
    status: str = Field(
        description="pending — не оплачено, sent — участник перевёл и ждёт подтверждения, "
        "paid — владелец подтвердил оплату"
    )
    is_overdue: bool = Field(description="Срок прошёл, а оплаты нет")
    method: str = Field(description="Способ оплаты. Сейчас: manual — перевод вручную")
    paid_at: datetime | None
    owner_name: str = Field(description="Кому переводить деньги — владелец группы")
    owner_phone: str = Field(description="Номер владельца для перевода (например, через Kaspi)")
    reminded_today: bool = Field(
        description="Сегодня участнику уже напоминали об этом счёте — снова можно будет завтра"
    )


class PeriodStatus(BaseModel):
    """Сводка по группе за месяц: кто оплатил, кто должен."""

    group_id: int
    service_name: str
    period: str
    total_to_collect: int = Field(description="Сколько владелец должен получить от участников")
    collected: int = Field(description="Сколько уже оплачено")
    outstanding: int = Field(description="Сколько ещё не оплачено")
    payments: list[PaymentOut]


# ---------- Оплата приложения для Android ----------


class PricingOut(BaseModel):
    """Цена приложения для Android — её показывает сайт, даже пока человек не вошёл."""

    enabled: bool = Field(description="Платное ли приложение. False — APK скачивается бесплатно")
    price: int = Field(description="Цена за месяц, ₸")


class AppAccessOut(BaseModel):
    """Оплачено ли приложение для Android у того, кто спрашивает."""

    enabled: bool = Field(description="Платное ли приложение. False — APK скачивается бесплатно")
    price: int = Field(description="Цена за месяц, ₸")
    kaspi_phone: str | None = Field(description="Номер, на который переводить (Kaspi или любой банк)")
    kaspi_name: str | None = Field(description="Имя получателя — его покажет банк при переводе")
    paid_until: date | None = Field(description="До какого дня оплачено. None — ещё не платили")
    waiting: bool = Field(description="Последний перевод команда ещё не проверила")
    can_download: bool = Field(description="Можно скачивать: команда подтвердила оплату или оплата выключена")


# ---------- Отзывы ----------


class FeedbackIn(BaseModel):
    """Отзыв о SubShare. На сайте его можно оставить и без входа."""

    stars: int = Field(ge=1, le=5, description="Оценка от 1 до 5")
    text: str = Field(default="", max_length=1000, description="Что понравилось и что улучшить")
    contact: str = Field(
        default="", max_length=100, description="Как ответить гостю сайта: почта, телефон или Telegram"
    )
    source: Literal["site", "app"] = Field(description="Где оставили отзыв: site — сайт, app — приложение")


class FeedbackOut(BaseModel):
    """Отзыв — для команды SubShare (admin.html)."""

    id: int
    stars: int
    text: str
    contact: str = Field(description="Контакт, который оставил гость сайта")
    source: str = Field(description="site или app")
    user_name: str | None = Field(description="Имя автора, если он вошёл в аккаунт")
    user_phone: str | None
    created_at: datetime


class FeedbackListOut(BaseModel):
    """Все отзывы: сколько их, средняя оценка и последние 200."""

    count: int
    average: float | None = Field(description="Средняя оценка, один знак после запятой. None — отзывов нет")
    items: list[FeedbackOut]
