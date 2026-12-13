"""
Модели — это описание таблиц в базе данных.

Каждый класс ниже = одна таблица, каждое поле = одна колонка.

    users                 — пользователи
    tokens                — ключи входа: выдаются при каждом входе
    login_requests        — входы через Telegram, которые ещё ждут подтверждения номера
    email_codes           — коды из писем: подтверждение почты и смена пароля
    subscription_groups   — группы подписок (например, «Netflix с друзьями»)
    memberships           — кто в какой группе состоит
    payments              — начисления: кто, сколько и за какой месяц должен заплатить
    messages              — сообщения в чатах групп
    ratings               — оценки: участники групп ставят друг другу от 1 до 5 звёзд
    app_payments          — оплата приложения для Android: переводы команде SubShare на Kaspi
    listings              — анкеты в «Поиске людей»: кто ищет участников, а кто — группу
    direct_messages       — личные сообщения: переписка двух людей из «Поиска людей»
    blocks                — кто кого заблокировал: тот не может писать и не видит анкет
    reports               — жалобы на людей и анкеты; их разбирает команда SubShare

Все суммы хранятся в целых тенге (int), а не в дробных числах:
с дробями (float) в деньгах легко получить ошибки округления.
"""

from datetime import date, datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base
from .logic import utcnow

# Статусы платежа
PAYMENT_PENDING = "pending"  # ещё не оплачено
PAYMENT_SENT = "sent"  # участник перевёл деньги и ждёт, когда владелец подтвердит
PAYMENT_PAID = "paid"  # оплачено: владелец получил деньги

# Способ оплаты. Платёжная система ещё выбирается, поэтому сейчас
# поддерживается только ручной перевод владельцу (Kaspi, перевод по номеру и т.п.).
# Когда подключим провайдера, добавятся значения вроде "halyk_epay" или "freedom_pay".
PAYMENT_METHOD_MANUAL = "manual"

# Статусы оплаты приложения для Android (таблица app_payments)
APP_PAYMENT_SENT = "sent"  # человек отметил перевод, команда ещё не проверила
APP_PAYMENT_PAID = "paid"  # команда нашла перевод в Kaspi и подтвердила
APP_PAYMENT_REJECTED = "rejected"  # команда перевод не нашла

# Виды анкет в «Поиске людей»
LISTING_OFFER = "offer"  # «Есть группа — ищу участников»: анкета привязана к группе владельца
LISTING_SEEK = "seek"  # «Ищу группу»: человек хочет вступить в чью-нибудь группу


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str] = mapped_column(String(20), unique=True)  # +7XXXXXXXXXX
    # Почта — у тех, кто зарегистрировался по почте (хранится маленькими буквами)
    email: Mapped[str | None] = mapped_column(String(254), unique=True, default=None)
    # Пароль — у тех, кто зарегистрировался по почте, и у демо-пользователей из seed.py
    # (хранится хешем, см. hash_password). Остальные входят через Telegram.
    password_hash: Mapped[str | None] = mapped_column(String(200), default=None)
    # id в Telegram: по нему бот пишет напоминания. None — человек ещё ни разу не входил
    # (например, его только добавили в группу по номеру). BigInteger: id бывают больше 2 млрд.
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, unique=True, default=None)
    language: Mapped[str] = mapped_column(String(2), default="ru")  # ru, kk или en
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    memberships: Mapped[list["Membership"]] = relationship(back_populates="user")


class Token(Base):
    """Ключ входа. Выдаётся при каждом входе, удаляется при выходе."""

    __tablename__ = "tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # Храним не сам ключ, а его хеш: даже если базу украдут, войти по ней не получится
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    user: Mapped["User"] = relationship()


class LoginRequest(Base):
    """
    Вход через Telegram. Приложение получает секретный код и открывает бота по ссылке
    с этим кодом; человек делится в боте своим номером, бот присылает ему код из 6 цифр,
    и с этим кодом приложение получает ключ входа.
    """

    __tablename__ = "login_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)  # хеш кода, как у ключей
    # Кто открыл бота по ссылке — от него и ждём номер
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, default=None)
    # Кто вошёл — заполняется, когда номер подтверждён
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), default=None)
    # Хеш кода из 6 цифр, который бот прислал человеку. Без него вход не завершить:
    # иначе, открыв по чужой ссылке бота и поделившись номером, человек впустил бы в свой аккаунт другого
    pin_hash: Mapped[str | None] = mapped_column(String(64), default=None)
    attempts: Mapped[int] = mapped_column(default=0)  # сколько раз ввели неверный код
    expires_at: Mapped[datetime]  # время UTC, после него код не действует


class EmailCode(Base):
    """
    Код из письма: подтверждение почты при регистрации или смена забытого пароля.
    Данные регистрации ждут здесь: аккаунт появится, только когда человек введёт код.
    """

    __tablename__ = "email_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), index=True)
    purpose: Mapped[str] = mapped_column(String(10))  # "register" или "reset" (смена пароля)
    code_hash: Mapped[str] = mapped_column(String(64))  # хеш кода, как у ключей входа
    attempts: Mapped[int] = mapped_column(default=0)  # сколько раз ввели неверный код
    expires_at: Mapped[datetime]  # время UTC, после него код не действует
    # Только для регистрации: из этого создадим аккаунт
    name: Mapped[str | None] = mapped_column(String(100), default=None)
    phone: Mapped[str | None] = mapped_column(String(20), default=None)
    password_hash: Mapped[str | None] = mapped_column(String(200), default=None)


class SubscriptionGroup(Base):
    __tablename__ = "subscription_groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))  # «Netflix с друзьями»
    service_name: Mapped[str] = mapped_column(String(100))  # «Netflix»
    total_price: Mapped[int]  # полная цена подписки в месяц, ₸
    currency: Mapped[str] = mapped_column(String(3), default="KZT")
    billing_day: Mapped[int]  # до какого числа месяца участники должны заплатить (1–28)
    max_members: Mapped[int]  # сколько человек допускает тариф
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # Код ссылки-приглашения: кто откроет ссылку с ним и войдёт, вступит в группу сам.
    # None — владелец ещё не делал ссылку. Новая ссылка — новый код, старая перестаёт работать
    invite_code: Mapped[str | None] = mapped_column(String(20), unique=True, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    owner: Mapped["User"] = relationship()
    memberships: Mapped[list["Membership"]] = relationship(
        back_populates="group",
        cascade="all, delete-orphan",
        order_by="Membership.id",  # порядок вступления
    )
    payments: Mapped[list["Payment"]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )
    # Сообщения чата удаляются вместе с группой
    messages: Mapped[list["Message"]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )
    # И анкета группы в «Поиске людей» — тоже (у группы она одна или её нет)
    listings: Mapped[list["Listing"]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )


class Membership(Base):
    """Связь «пользователь состоит в группе». Владелец группы тоже участник."""

    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("group_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("subscription_groups.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    joined_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # До какого сообщения чата участник уже дочитал (id сообщения; 0 — ещё ничего не читал).
    # Чужие сообщения новее этого — «новые»: их число видно на карточке группы
    chat_read_id: Mapped[int] = mapped_column(default=0)

    group: Mapped["SubscriptionGroup"] = relationship(back_populates="memberships")
    user: Mapped["User"] = relationship(back_populates="memberships")


class Payment(Base):
    """
    Начисление за один месяц для одного участника.
    Владелец сам платит сервису, поэтому начисления создаются только для остальных.
    """

    __tablename__ = "payments"
    __table_args__ = (UniqueConstraint("group_id", "user_id", "period"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("subscription_groups.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    period: Mapped[str] = mapped_column(String(7))  # месяц в формате "2026-10"
    amount: Mapped[int]  # сумма к оплате, ₸ (запоминается на момент начисления)
    due_date: Mapped[date]  # срок оплаты
    status: Mapped[str] = mapped_column(String(20), default=PAYMENT_PENDING)
    method: Mapped[str] = mapped_column(String(30), default=PAYMENT_METHOD_MANUAL)
    # Номер транзакции у платёжного провайдера. Пока пусто — заполнится,
    # когда будет подключена платёжная система (Halyk ePay, Freedom Pay и т.п.).
    external_id: Mapped[str | None] = mapped_column(String(100), default=None)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    # Когда бот последний раз напоминал об оплате — чтобы в один день не напомнить дважды
    reminded_on: Mapped[date | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    group: Mapped["SubscriptionGroup"] = relationship(back_populates="payments")
    user: Mapped["User"] = relationship()


class Message(Base):
    """Сообщение в чате группы. Читать и писать в чат могут только участники группы."""

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("subscription_groups.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))  # кто написал
    text: Mapped[str] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)  # время UTC
    edited_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)  # когда автор изменил текст
    # Ответ на другое сообщение этого же чата. Без внешнего ключа (ForeignKey) нарочно: исходное
    # сообщение могут удалить, а ответ останется — вместо цитаты будет «Сообщение удалено»
    reply_to_id: Mapped[int | None] = mapped_column(default=None)
    pinned_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)  # когда закрепили (одно на чат)

    group: Mapped["SubscriptionGroup"] = relationship(back_populates="messages")
    user: Mapped["User"] = relationship()


class Rating(Base):
    """
    Оценка: участник группы поставил другому участнику от 1 до 5 звёзд.
    От одного человека другому — одна оценка на все группы; её можно поменять.
    Другие видят только среднюю оценку и число оценок — без имён.
    """

    __tablename__ = "ratings"
    __table_args__ = (UniqueConstraint("from_user_id", "to_user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    from_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))  # кто оценил
    to_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)  # кого оценили
    stars: Mapped[int]  # от 1 до 5
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class AppPayment(Base):
    """
    Оплата приложения для Android на месяц (30 дней). Деньги идут команде SubShare:
    человек переводит их на Kaspi по номеру и отмечает перевод на сайте, а команда
    находит перевод в Kaspi и подтверждает его на странице admin.html.
    """

    __tablename__ = "app_payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    amount: Mapped[int]  # сколько человек перевёл, ₸
    status: Mapped[str] = mapped_column(String(20), default=APP_PAYMENT_SENT)
    # До какого дня оплачено. Продление начинается с конца прошлой оплаты — дни не теряются
    paid_until: Mapped[date]
    # Когда бот последний раз напоминал продлить — чтобы в один день не напомнить дважды
    reminded_on: Mapped[date | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)  # когда отметил перевод, UTC
    checked_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)  # когда проверила команда

    user: Mapped["User"] = relationship()


class Listing(Base):
    """
    Анкета в «Поиске людей». Два вида (kind):
      offer — владелец группы ищет участников: анкета привязана к группе, все видят долю
              и свободные места;
      seek  — человек ищет группу: владельцы групп могут пригласить его к себе.
    Телефон автора в анкете не показываем: знакомятся в личном чате (direct_messages).
    """

    __tablename__ = "listings"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)  # автор
    kind: Mapped[str] = mapped_column(String(10))  # LISTING_OFFER или LISTING_SEEK
    service_name: Mapped[str] = mapped_column(String(100))  # «Spotify»
    text: Mapped[str] = mapped_column(String(300), default="")  # пара слов от автора
    # Группа — только у анкеты «ищу участников». unique: у одной группы — одна анкета
    group_id: Mapped[int | None] = mapped_column(
        ForeignKey("subscription_groups.id"), unique=True, default=None
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    user: Mapped["User"] = relationship()
    group: Mapped["SubscriptionGroup | None"] = relationship(back_populates="listings")


class DirectMessage(Base):
    """
    Личное сообщение: переписка двух людей, которые познакомились в «Поиске людей».
    Владелец группы может прислать в чат приглашение в свою группу (invite_group_id) —
    человек вступит сам, кнопкой в чате.
    """

    __tablename__ = "direct_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    from_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)  # кто написал
    to_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)  # кому
    text: Mapped[str] = mapped_column(String(1000), default="")  # у приглашения текста нет
    # В какую группу приглашают. Без внешнего ключа (ForeignKey) нарочно: группу могут
    # удалить, а сообщение останется — приглашение тогда просто перестанет работать
    invite_group_id: Mapped[int | None] = mapped_column(default=None)
    is_read: Mapped[bool] = mapped_column(default=False)  # получатель уже открыл переписку
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)  # время UTC
    edited_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)  # когда автор изменил текст
    # Ответ на другое сообщение этого же чата. Без внешнего ключа (ForeignKey) нарочно: исходное
    # сообщение могут удалить, а ответ останется — вместо цитаты будет «Сообщение удалено»
    reply_to_id: Mapped[int | None] = mapped_column(default=None)
    pinned_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)  # когда закрепили (одно на чат)


class Block(Base):
    """
    Человек заблокировал другого. Тогда они не могут писать друг другу
    и не видят анкет друг друга — пока заблокировавший не разблокирует.
    """

    __tablename__ = "blocks"
    __table_args__ = (UniqueConstraint("user_id", "blocked_user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)  # кто заблокировал
    blocked_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)  # кого
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Report(Base):
    """
    Жалоба на человека: на его анкету или на сообщения в личном чате.
    Команда SubShare видит жалобы на странице admin.html и может удалить анкету.
    """

    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    from_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))  # кто пожаловался
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)  # на кого
    # Анкета, на которую жаловались. Без внешнего ключа нарочно: анкету могут удалить,
    # а жалоба должна остаться
    listing_id: Mapped[int | None] = mapped_column(default=None)
    reason: Mapped[str] = mapped_column(String(20))  # fraud, spam, rude или other
    # Что увидит команда: текст анкеты или последние сообщения этого человека в чате.
    # Копия на момент жалобы — даже если человек потом всё удалит
    details: Mapped[str] = mapped_column(String(2000), default="")
    resolved: Mapped[bool] = mapped_column(default=False)  # команда разобралась
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    from_user: Mapped["User"] = relationship(foreign_keys=[from_user_id])
    user: Mapped["User"] = relationship(foreign_keys=[user_id])


class Feedback(Base):
    """
    Отзыв о SubShare: оценка от 1 до 5 и текст. Оставляют на сайте (можно и без входа)
    или в приложении. Команда читает отзывы на странице admin.html, о новом ей пишет бот.
    """

    __tablename__ = "feedback"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Кто оставил. None — гость сайта, который не входил в аккаунт
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), default=None, index=True)
    stars: Mapped[int]  # 1–5
    text: Mapped[str] = mapped_column(String(1000), default="")
    # Как ответить гостю (почта, телефон или Telegram) — если он сам это написал
    contact: Mapped[str] = mapped_column(String(100), default="")
    source: Mapped[str] = mapped_column(String(10))  # site или app
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    user: Mapped["User | None"] = relationship()
