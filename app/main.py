"""
Главный файл API SubShare.

Здесь описаны эндпоинты — адреса, к которым будет обращаться мобильное приложение.
После запуска сервера откройте http://127.0.0.1:8000/docs — там можно
посмотреть и попробовать все эндпоинты прямо в браузере.

Почти все эндпоинты работают только с ключом входа — см. get_current_user ниже.
Тексты ошибок — на языке приложения (ru, kk, en): см. tr в i18n.py.
"""

import hmac
import os
import threading
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from . import mail, models, schemas, telegram
from .database import Base, engine, get_db
from .i18n import LANGUAGES, current_language, pick_language, tr
from .logic import (
    check_password,
    due_date_for,
    format_tenge,
    hash_password,
    hash_token,
    is_valid_period,
    new_digit_code,
    new_invite_code,
    new_token,
    normalize_email,
    normalize_phone,
    split_price,
    today_kz,
    utcnow,
)

# Адрес веб-версии приложения — бот даёт на неё ссылку
APP_URL = os.getenv("APP_URL", "https://subshare-kz.onrender.com")
# Секрет для ежедневных задач (POST /tasks/daily). На Render его создаёт сам Render
CRON_SECRET = os.getenv("CRON_SECRET", "")
# Сколько действует ссылка для входа через Telegram
LOGIN_CODE_TTL = timedelta(minutes=10)
# Код из письма: сколько действует и как часто можно просить новый
EMAIL_CODE_TTL = timedelta(minutes=15)
EMAIL_RESEND_AFTER = timedelta(minutes=1)
# Сколько раз можно ошибиться в коде из 6 цифр (из письма или от бота) — потом код сгорает
CODE_ATTEMPTS = 5
# Сколько сообщений чата сервер отдаёт за один запрос
CHAT_PAGE = 50
# Номера команды SubShare через запятую: им доступна статистика (GET /admin/stats,
# страница admin.html на сайте). На Render задаётся в Environment. Не задано — не видит никто
ADMIN_PHONES = {
    phone for phone in map(normalize_phone, os.getenv("ADMIN_PHONES", "").split(",")) if phone
}
# Приложение для Android платное: человек переводит APP_PRICE ₸ на Kaspi по номеру KASPI_PHONE
# и отмечает перевод на сайте. Команда проверяет переводы на admin.html — после подтверждения
# человек может скачать APK.
# Номер не задан (на компьютере) — оплата выключена и APK скачивается бесплатно.
# На Render задаются в Environment; KASPI_NAME — имя получателя, его покажет банк при переводе
KASPI_PHONE = normalize_phone(os.getenv("KASPI_PHONE", "")) or ""
KASPI_NAME = os.getenv("KASPI_NAME", "").strip()
APP_PRICE = int(os.getenv("APP_PRICE", "490"))  # цена за месяц, ₸
APP_PAID_DAYS = 30  # на сколько дней хватает одной оплаты


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # При запуске сервера создаём таблицы, если их ещё нет, и подключаем бота.
    # Бота — в фоне: если Telegram отвечает медленно, сервер всё равно сразу начнёт работать
    Base.metadata.create_all(bind=engine)
    threading.Thread(target=telegram.setup, args=(os.getenv("RENDER_EXTERNAL_URL"),), daemon=True).start()
    yield


app = FastAPI(
    title="SubShare API",
    description=(
        "Сервис для совместной оплаты подписок: группы, доли, статусы оплаты.\n\n"
        "Люди входят через Telegram-бота. **Как попробовать здесь:** запустите `python seed.py`, "
        "выполните `POST /login` (демо: +77010000001, пароль demo2026), скопируйте `token` "
        "из ответа, нажмите **Authorize** и вставьте его."
    ),
    version="0.7.0",
    lifespan=lifespan,
)

# Веб-версия приложения открывается с другого адреса (домена), чем API.
# Без этой настройки браузер не даст ей обращаться к серверу (правило CORS).
# Ключ входа приходит в заголовке Authorization, а не в куки, поэтому запросы
# с любого адреса разрешать безопасно: без ключа чужие данные всё равно не отдадим.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def use_request_language(request: Request, call_next):
    # Приложение присылает язык в заголовке Accept-Language — на нём и отвечаем
    current_language.set(pick_language(request.headers.get("accept-language")))
    return await call_next(request)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    # Базовая защита: браузер не угадывает тип ответа по содержимому,
    # не показывает API внутри чужих страниц и не передаёт адрес страницы дальше
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.exception_handler(IntegrityError)
async def duplicate_error(_request, _exc):
    # Два одинаковых запроса пришли одновременно (двойное нажатие, повтор, пока сервер
    # «просыпается»), и база не дала создать дубликат. Отвечаем понятной ошибкой, а не 500.
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={
            "detail": tr(
                "Эти данные уже сохранены — обновите экран",
                "Бұл деректер сақталып қойған — экранды жаңартыңыз",
                "This has already been saved — refresh the screen",
            )
        },
    )


# ---------- Вспомогательные функции ----------


# Ключ входа приложение присылает в заголовке «Authorization: Bearer <ключ>».
# Из-за этого в документации /docs появляется кнопка Authorize.
# auto_error=False: если ключа нет, отвечаем своим понятным текстом (см. find_token).
bearer = HTTPBearer(auto_error=False, description="Ключ входа (token) из ответа на вход")


def find_token(db: Session, credentials: HTTPAuthorizationCredentials | None) -> models.Token:
    """Находит в базе ключ входа из заголовка Authorization. Нет ключа или он неверный — 401."""
    if credentials is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            tr("Войдите в аккаунт", "Аккаунтқа кіріңіз", "Please sign in"),
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = db.scalar(
        select(models.Token).where(models.Token.token_hash == hash_token(credentials.credentials))
    )
    if token is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            tr(
                "Ключ входа недействителен — войдите снова",
                "Кіру кілті жарамсыз — қайта кіріңіз",
                "Your session has expired — please sign in again",
            ),
            headers={"WWW-Authenticate": "Bearer"},
        )
    return token


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> models.User:
    """
    Кто делает запрос — узнаём по ключу входа.
    Эндпоинт, которому это нужно, добавляет параметр user: models.User = Depends(get_current_user).
    """
    return find_token(db, credentials).user


def issue_token(db: Session, user: models.User) -> schemas.AuthOut:
    """Выдаёт новый ключ входа. В базу пишем только его хеш, а сам ключ — в ответ."""
    token = new_token()
    db.add(models.Token(user_id=user.id, token_hash=hash_token(token)))
    db.commit()
    db.refresh(user)
    return schemas.AuthOut(token=token, user=schemas.UserOut.model_validate(user))


def group_not_found(group_id: int) -> HTTPException:
    return HTTPException(
        status.HTTP_404_NOT_FOUND,
        tr(f"Группа {group_id} не найдена", f"{group_id} тобы табылмады", f"Group {group_id} not found"),
    )


def get_my_group(db: Session, group_id: int, user: models.User) -> models.SubscriptionGroup:
    """Группа, в которой состоит пользователь. Чужую группу не показываем — как будто её нет."""
    group = db.get(models.SubscriptionGroup, group_id)
    if group is None or not any(m.user_id == user.id for m in group.memberships):
        raise group_not_found(group_id)
    return group


def check_owner(group: models.SubscriptionGroup, user: models.User) -> None:
    if group.owner_id != user.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            tr(
                "Это может только владелец группы",
                "Мұны тек топ иесі жасай алады",
                "Only the group owner can do this",
            ),
        )


def check_admin(user: models.User) -> None:
    """Страницы команды SubShare — только номерам из ADMIN_PHONES."""
    if user.phone not in ADMIN_PHONES:
        raise HTTPException(status.HTTP_403_FORBIDDEN, tr("Нет доступа", "Рұқсат жоқ", "Access denied"))


def find_membership(group: models.SubscriptionGroup, user_id: int) -> models.Membership | None:
    """Участие человека в группе. None — его в группе нет."""
    return next((m for m in group.memberships if m.user_id == user_id), None)


def not_a_member() -> HTTPException:
    return HTTPException(
        status.HTTP_404_NOT_FOUND,
        tr("Этого человека нет в группе", "Бұл адам топта жоқ", "This person is not in the group"),
    )


def find_user_by_phone(db: Session, phone: str) -> models.User | None:
    return db.scalar(select(models.User).where(models.User.phone == phone))


def find_user_by_email(db: Session, email: str) -> models.User | None:
    return db.scalar(select(models.User).where(models.User.email == email))


def check_email_and_phone_free(db: Session, email: str, phone: str) -> None:
    """Регистрация по почте: почта и номер ещё не заняты. Иначе — 409."""
    if find_user_by_email(db, email):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            tr(
                "Эта почта уже зарегистрирована — войдите",
                "Бұл пошта тіркелген — кіріңіз",
                "This email is already registered — please sign in",
            ),
        )
    # Номер при регистрации по почте не проверяется. Если бы мы принимали занятый номер,
    # любой мог бы ввести чужой и получить чужие группы. Номер подтверждает только Telegram
    if find_user_by_phone(db, phone):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            tr(
                "Этот номер уже есть в SubShare — войдите через Telegram",
                "Бұл нөмір SubShare-де бар — Telegram арқылы кіріңіз",
                "This number is already in SubShare — please sign in with Telegram",
            ),
        )


def send_email_code(db: Session, email: str, purpose: str, **registration) -> schemas.EmailCodeOut:
    """
    Присылает на почту код из 6 цифр. purpose — "register" (подтвердить почту) или "reset"
    (сменить пароль). registration — имя, номер и хеш пароля: из них потом создадим аккаунт.
    """
    latest = db.scalar(
        select(models.EmailCode)
        .where(models.EmailCode.email == email, models.EmailCode.purpose == purpose)
        .order_by(models.EmailCode.id.desc())
    )
    # Новый код — не чаще раза в минуту: через Gmail можно отправить только 100 писем в день
    if latest and latest.expires_at - EMAIL_CODE_TTL + EMAIL_RESEND_AFTER > utcnow():
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            tr(
                "Письмо уже отправлено — новый код можно запросить через минуту",
                "Хат жіберілді — жаңа кодты бір минуттан кейін сұрауға болады",
                "We've just sent you an email — you can request a new code in a minute",
            ),
        )
    # Прежний код этой почты больше не нужен, а заодно убираем все устаревшие
    db.execute(
        delete(models.EmailCode).where(
            models.EmailCode.email == email, models.EmailCode.purpose == purpose
        )
    )
    db.execute(delete(models.EmailCode).where(models.EmailCode.expires_at < utcnow()))
    code = new_digit_code()
    db.add(
        models.EmailCode(
            email=email,
            purpose=purpose,
            code_hash=hash_token(code),
            expires_at=utcnow() + EMAIL_CODE_TTL,
            **registration,
        )
    )
    if purpose == "register":
        text = tr(
            f"Ваш код для регистрации в SubShare: {code}\n\nОн действует 15 минут. "
            "Если вы не регистрировались в SubShare, просто не обращайте внимания на это письмо.",
            f"SubShare-ге тіркелу коды: {code}\n\nОл 15 минут жарамды. "
            "Егер сіз SubShare-ге тіркелмеген болсаңыз, бұл хатқа мән бермеңіз.",
            f"Your SubShare sign-up code: {code}\n\nIt is valid for 15 minutes. "
            "If you didn't sign up for SubShare, just ignore this email.",
        )
    else:
        text = tr(
            f"Код для смены пароля в SubShare: {code}\n\nОн действует 15 минут. Если вы не просили "
            "сменить пароль, не обращайте внимания на это письмо — пароль останется прежним.",
            f"SubShare-де құпиясөзді ауыстыру коды: {code}\n\nОл 15 минут жарамды. Егер құпиясөзді "
            "ауыстыруды сұрамаған болсаңыз, бұл хатқа мән бермеңіз — құпиясөз өзгермейді.",
            f"Your SubShare password reset code: {code}\n\nIt is valid for 15 minutes. If you didn't "
            "ask to reset your password, ignore this email — your password will stay the same.",
        )
    subject = tr(f"Код SubShare: {code}", f"SubShare коды: {code}", f"SubShare code: {code}")
    if not mail.send(email, subject, text):
        db.rollback()
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            tr(
                "Не получилось отправить письмо — попробуйте позже",
                "Хат жіберілмеді — кейінірек қайталап көріңіз",
                "Couldn't send the email — please try again later",
            ),
        )
    db.commit()
    return schemas.EmailCodeOut(expires_in=int(EMAIL_CODE_TTL.total_seconds()))


def check_email_code(db: Session, email: str, purpose: str, code: str) -> models.EmailCode:
    """Проверяет код из письма. Кода нет или он устарел — 410, неверный — 400."""
    request = db.scalar(
        select(models.EmailCode)
        .where(models.EmailCode.email == email, models.EmailCode.purpose == purpose)
        .where(models.EmailCode.expires_at >= utcnow())
        # Пока этот запрос проверяет код, другой с той же почтой ждёт: иначе одновременными
        # запросами можно было бы перебрать больше кодов, чем разрешено
        .with_for_update()
    )
    if request is None:
        raise HTTPException(
            status.HTTP_410_GONE,
            tr(
                "Код устарел — запросите новый",
                "Кодтың мерзімі өтті — жаңасын сұраңыз",
                "The code has expired — please request a new one",
            ),
        )
    if not hmac.compare_digest(request.code_hash, hash_token(code)):
        # Ошибиться можно только несколько раз — иначе 6 цифр можно было бы подобрать перебором
        request.attempts += 1
        if request.attempts >= CODE_ATTEMPTS:
            db.delete(request)
            db.commit()
            raise HTTPException(
                status.HTTP_410_GONE,
                tr(
                    "Слишком много неверных попыток — запросите новый код",
                    "Қате әрекеттер тым көп — жаңа код сұраңыз",
                    "Too many wrong attempts — please request a new code",
                ),
            )
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, tr("Неверный код", "Код қате", "Wrong code"))
    return request


def find_login_request(db: Session, code: str) -> models.LoginRequest | None:
    """
    Вход через Telegram по коду из ссылки. Устаревший код не находим. Пока запрос с этим
    кодом не закончился, другой такой же ждёт (FOR UPDATE): один вход — один ключ.
    """
    return db.scalar(
        select(models.LoginRequest)
        .where(models.LoginRequest.code_hash == hash_token(code))
        .where(models.LoginRequest.expires_at >= utcnow())
        .with_for_update()
    )


def add_member_to_group(db: Session, group: models.SubscriptionGroup, user_id: int) -> None:
    """Добавляет пользователя в группу, если он ещё не в ней и есть свободное место."""
    if find_membership(group, user_id):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            tr("Этот человек уже в группе", "Бұл адам топта бар", "This person is already in the group"),
        )
    if len(group.memberships) >= group.max_members:
        limit = group.max_members
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            tr(
                f"В группе уже максимум участников ({limit})",
                f"Топтағы қатысушылар саны шегіне жетті ({limit})",
                f"The group is full ({limit} members)",
            ),
        )
    # Прошлые сообщения чата новичок прочитать сможет, но новыми они для него не считаются
    last_message_id = db.scalar(
        select(func.max(models.Message.id)).where(models.Message.group_id == group.id)
    )
    group.memberships.append(models.Membership(user_id=user_id, chat_read_id=last_message_id or 0))


def find_group_by_invite(db: Session, code: str) -> models.SubscriptionGroup:
    """Группа по коду из ссылки-приглашения. Нет такой (ссылку заменили или в ней ошибка) — 404."""
    group = db.scalar(
        select(models.SubscriptionGroup).where(models.SubscriptionGroup.invite_code == code)
    )
    if group is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            tr(
                "Приглашение не работает: владелец сделал новую ссылку или в ссылке ошибка",
                "Шақыру жарамсыз: иесі жаңа сілтеме жасады немесе сілтемеде қате бар",
                "This invite doesn't work: the owner made a new link, or the link has a typo",
            ),
        )
    return group


def invite_link_out(group: models.SubscriptionGroup) -> schemas.InviteLinkOut:
    # Ссылка ведёт на веб-версию приложения (сайт/app): она откроется на любом телефоне
    return schemas.InviteLinkOut(
        code=group.invite_code, url=f"{APP_URL}/app/join/{group.invite_code}"
    )


def check_period(period: str) -> None:
    if not is_valid_period(period):
        raise HTTPException(
            422,
            tr(
                "Месяц нужно указать в формате ГГГГ-ММ, например 2026-10",
                "Айды ЖЖЖЖ-АА пішімінде көрсетіңіз, мысалы 2026-10",
                "Use the YYYY-MM month format, for example 2026-10",
            ),
        )


def create_invoices(group: models.SubscriptionGroup, period: str) -> list[models.Payment]:
    """
    Выставляет счета за месяц тем участникам, у кого их ещё нет (владельцу — никогда:
    он сам платит сервису). Возвращает новые счета, чтобы бот сообщил о них.
    """
    existing = {p.user_id for p in group.payments if p.period == period}
    shares = split_price(group.total_price, len(group.memberships))
    due = due_date_for(period, group.billing_day)
    new_payments = []
    for membership, share in zip(group.memberships, shares):
        if membership.user_id == group.owner_id or membership.user_id in existing:
            continue
        payment = models.Payment(user_id=membership.user_id, period=period, amount=share, due_date=due)
        group.payments.append(payment)
        new_payments.append(payment)
    return new_payments


def get_payment(db: Session, payment_id: int, user: models.User) -> models.Payment:
    """Платёж, который касается пользователя: он плательщик или владелец группы."""
    payment = db.get(models.Payment, payment_id)
    if payment is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            tr(f"Платёж {payment_id} не найден", f"{payment_id} төлемі табылмады", f"Payment {payment_id} not found"),
        )
    if user.id not in (payment.user_id, payment.group.owner_id):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            tr(
                "Этот платёж может отметить только плательщик или владелец группы",
                "Бұл төлемді тек төлеуші немесе топ иесі белгілей алады",
                "Only the payer or the group owner can update this payment",
            ),
        )
    return payment


def check_not_paid(payment: models.Payment) -> None:
    if payment.status == models.PAYMENT_PAID:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            tr("Этот платёж уже оплачен", "Бұл төлем төленіп қойған", "This payment is already paid"),
        )


# Сообщения бота о платежах: {service}, {amount} и т.д. подставляются в payment_message
PAYMENT_MESSAGES = {
    "new": (
        "Новый счёт SubShare: {service} за {period} — {amount}, срок до {due}. "
        "Переведите владельцу {owner} ({phone}) и отметьте перевод в приложении.",
        "SubShare жаңа шоты: {service}, {period} — {amount}, мерзімі {due} дейін. "
        "Иесіне {owner} ({phone}) аударып, қосымшада белгілеңіз.",
        "New SubShare bill: {service} for {period} — {amount}, due {due}. "
        "Send it to the owner {owner} ({phone}) and mark it in the app.",
    ),
    "tomorrow": (
        "Напоминание SubShare: завтра срок оплаты {service} — {amount}. "
        "Переведите владельцу {owner} ({phone}) и отметьте перевод в приложении.",
        "SubShare еске салады: ертең {service} төлемінің мерзімі — {amount}. "
        "Иесіне {owner} ({phone}) аударып, қосымшада белгілеңіз.",
        "SubShare reminder: your {service} payment of {amount} is due tomorrow. "
        "Send it to {owner} ({phone}) and mark it in the app.",
    ),
    "overdue": (
        "SubShare: оплата {service} просрочена — {amount}, срок был {due}. "
        "Переведите владельцу {owner} ({phone}) и отметьте перевод в приложении.",
        "SubShare: {service} төлемінің мерзімі өтті — {amount}, мерзімі {due} болатын. "
        "Иесіне {owner} ({phone}) аударып, қосымшада белгілеңіз.",
        "SubShare: your {service} payment of {amount} is overdue (it was due {due}). "
        "Send it to {owner} ({phone}) and mark it in the app.",
    ),
    "sent": (
        "SubShare: {name} — перевод {amount} за {service} ({period}). "
        "Проверьте поступление и подтвердите в приложении.",
        "SubShare: {name} — {service} үшін {amount} аударым ({period}). "
        "Түскенін тексеріп, қосымшада растаңыз.",
        "SubShare: {name} sent {amount} for {service} ({period}). "
        "Check that it arrived and confirm it in the app.",
    ),
    "paid": (
        "SubShare: владелец подтвердил оплату {service} за {period} — {amount}. Спасибо!",
        "SubShare: иесі {service} төлемін растады ({period}) — {amount}. Рақмет!",
        "SubShare: the owner confirmed your {service} payment for {period} — {amount}. Thank you!",
    ),
    "not_received": (
        "SubShare: владелец не получил перевод {amount} за {service} ({period}). "
        "Проверьте перевод и отметьте его снова.",
        "SubShare: иесі {service} үшін {amount} аударымды алмады ({period}). "
        "Аударымды тексеріп, қайта белгілеңіз.",
        "SubShare: the owner didn't receive your {amount} for {service} ({period}). "
        "Please check the transfer and mark it again.",
    ),
    # Владелец нажал «Напомнить» у должника
    "remind": (
        "{owner} напоминает через SubShare: {service} за {period} — {amount}, срок {due}. "
        "Переведите владельцу ({phone}) и отметьте перевод в приложении.",
        "{owner} SubShare арқылы еске салады: {service}, {period} — {amount}, мерзімі {due}. "
        "Иесіне ({phone}) аударып, қосымшада белгілеңіз.",
        "{owner} sent you a SubShare reminder: {service} for {period} — {amount}, due {due}. "
        "Send it to the owner ({phone}) and mark it in the app.",
    ),
}

# О каких платежах пишем и на почту — тем, кто входит по почте (Telegram у них нет):
# новый счёт и напоминания. Остальное — только в Telegram: Gmail отправляет не больше
# 100 писем в день, их нужно беречь для кодов входа
EMAIL_KINDS = {"new", "tomorrow", "overdue", "remind"}


def send_to(tasks: BackgroundTasks, person: models.User, text: str, subject: str | None = None) -> bool:
    """
    Сообщение человеку: в Telegram, если он входил через бота, а иначе — письмом, если
    у него есть почта и задана тема письма subject. False — написать некуда (например,
    человека добавили в группу по номеру, а он ещё ни разу не входил).
    Отправляет FastAPI уже после ответа (tasks) — так приложению не нужно ждать Telegram и почту.
    """
    if person.telegram_id:
        tasks.add_task(telegram.send_message, person.telegram_id, text)
        return True
    if subject and person.email:
        tasks.add_task(mail.send, person.email, subject, f"{text}\n\n{APP_URL}/app/")
        return True
    return False


def notify(tasks: BackgroundTasks, kind: str, payment: models.Payment) -> bool:
    """Сообщение о платеже: о переводе — владельцу, остальное — плательщику. Как — см. send_to."""
    to = payment.group.owner if kind == "sent" else payment.user
    text = tr(*PAYMENT_MESSAGES[kind], lang=to.language).format(
        service=payment.group.service_name,
        period=payment.period,
        amount=format_tenge(payment.amount),
        due=payment.due_date.strftime("%d.%m.%Y"),
        owner=payment.group.owner.name,
        phone=payment.group.owner.phone,
        name=payment.user.name,
    )
    subject = None
    if kind in EMAIL_KINDS:
        subject = tr(
            "SubShare: оплата подписки", "SubShare: жазылым төлемі", "SubShare: subscription payment",
            lang=to.language,
        )
    return send_to(tasks, to, text, subject)


# Сообщения об оплате приложения для Android: {amount}, {url} и т.д. подставляются в app_message
APP_MESSAGES = {
    # Команде: человек отметил перевод — его нужно найти в Kaspi
    "team": (
        "SubShare: перевод за приложение — {amount} от {name} ({phone}). "
        "Проверьте Kaspi и подтвердите на странице {url}",
        "SubShare: қосымша үшін аударым — {amount}, жіберуші {name} ({phone}). "
        "Kaspi-ді тексеріп, мына бетте растаңыз: {url}",
        "SubShare: app payment of {amount} from {name} ({phone}). "
        "Check Kaspi and confirm it on {url}",
    ),
    "confirmed": (
        "SubShare: оплата получена — спасибо! Приложение для Android оплачено до {date}. Скачать: {url}",
        "SubShare: төлем алынды — рақмет! Android қосымшасы {date} дейін төленді. Жүктеу: {url}",
        "SubShare: payment received — thank you! The Android app is paid until {date}. Download: {url}",
    ),
    "rejected": (
        "SubShare: мы не нашли ваш перевод {amount} за приложение. "
        "Проверьте перевод и отметьте его снова на сайте: {url}",
        "SubShare: қосымша үшін {amount} аударымыңызды таппадық. "
        "Аударымды тексеріп, сайтта қайта белгілеңіз: {url}",
        "SubShare: we couldn't find your {amount} app payment. "
        "Please check the transfer and mark it again on the website: {url}",
    ),
    "renew": (
        "SubShare: сегодня последний оплаченный день приложения для Android. "
        "Чтобы продлить на месяц, переведите {amount} и отметьте перевод на сайте: {url}",
        "SubShare: бүгін — Android қосымшасының төленген соңғы күні. "
        "Бір айға ұзарту үшін {amount} аударып, сайтта белгілеңіз: {url}",
        "SubShare: today is the last paid day of the Android app. "
        "To renew for a month, send {amount} and mark it on the website: {url}",
    ),
}


def app_message(tasks: BackgroundTasks, kind: str, person: models.User, **values) -> bool:
    """Сообщение об оплате приложения: в Telegram или письмом (см. send_to)."""
    text = tr(*APP_MESSAGES[kind], lang=person.language).format(
        url=f"{APP_URL}/#download", **values
    )
    subject = tr(
        "SubShare: оплата приложения", "SubShare: қосымша төлемі", "SubShare: app payment",
        lang=person.language,
    )
    return send_to(tasks, person, text, subject)


def team(db: Session) -> list[models.User]:
    """Команда SubShare — аккаунты с номерами из ADMIN_PHONES."""
    return db.scalars(select(models.User).where(models.User.phone.in_(ADMIN_PHONES))).all()


def notify_team(tasks: BackgroundTasks, db: Session, payment: models.AppPayment) -> None:
    """Команде (ADMIN_PHONES) — в Telegram: пришёл перевод за приложение, его нужно проверить."""
    for person in team(db):
        text = tr(*APP_MESSAGES["team"], lang=person.language).format(
            amount=format_tenge(payment.amount),
            name=payment.user.name,
            phone=payment.user.phone,
            url=f"{APP_URL}/admin.html",
        )
        send_to(tasks, person, text)  # без темы: команде — только в Telegram


def app_paid_until(db: Session, user: models.User) -> date | None:
    """До какого дня у человека оплачено приложение (переводы, которые не нашлись, не в счёт)."""
    return db.scalar(
        select(func.max(models.AppPayment.paid_until))
        .where(models.AppPayment.user_id == user.id)
        .where(models.AppPayment.status != models.APP_PAYMENT_REJECTED)
    )


def app_access(db: Session, user: models.User) -> schemas.AppAccessOut:
    """Оплачено ли приложение. Скачивать можно только по переводу, который команда
    подтвердила на admin.html; отмеченный, но не проверенный перевод — ещё нет."""
    paid_until = app_paid_until(db, user)
    confirmed_until = db.scalar(
        select(func.max(models.AppPayment.paid_until))
        .where(models.AppPayment.user_id == user.id)
        .where(models.AppPayment.status == models.APP_PAYMENT_PAID)
    )
    waiting = db.scalar(
        select(func.count())
        .select_from(models.AppPayment)
        .where(models.AppPayment.user_id == user.id)
        .where(models.AppPayment.status == models.APP_PAYMENT_SENT)
    )
    paid = confirmed_until is not None and confirmed_until >= today_kz()
    return schemas.AppAccessOut(
        enabled=bool(KASPI_PHONE),
        price=APP_PRICE,
        kaspi_phone=KASPI_PHONE or None,
        kaspi_name=KASPI_NAME or None,
        paid_until=paid_until,
        waiting=waiting > 0,
        can_download=not KASPI_PHONE or paid,
    )


def app_payment_to_schema(payment: models.AppPayment) -> schemas.AppPaymentOut:
    return schemas.AppPaymentOut(
        id=payment.id,
        user_name=payment.user.name,
        phone=payment.user.phone,
        email=payment.user.email,
        amount=payment.amount,
        status=payment.status,
        paid_until=payment.paid_until,
        # Время UTC — с поясом: страница покажет его по часам компьютера
        created_at=payment.created_at.replace(microsecond=0, tzinfo=timezone.utc),
    )


def average_ratings(db: Session, user_ids: list[int]) -> dict[int, tuple[float, int]]:
    """
    Средняя оценка (с одним знаком после запятой) и число оценок у каждого из user_ids —
    одним запросом к базе. Кого ещё никто не оценил, того в ответе нет.
    """
    rows = db.execute(
        select(models.Rating.to_user_id, func.avg(models.Rating.stars), func.count())
        .where(models.Rating.to_user_id.in_(user_ids))
        .group_by(models.Rating.to_user_id)
    ).all()
    return {user_id: (round(float(average), 1), count) for user_id, average, count in rows}


def group_to_schema(
    db: Session, group: models.SubscriptionGroup, user: models.User
) -> schemas.GroupOut:
    """
    Собирает ответ о группе для пользователя user: долю и рейтинг каждого участника
    (и сколько звёзд ему поставил сам user) и сколько в чате новых для user сообщений.
    """
    shares = split_price(group.total_price, len(group.memberships))
    ids = [m.user_id for m in group.memberships]
    ratings = average_ratings(db, ids)
    # Оценки, которые user сам поставил участникам: {id участника: звёзды}
    my_stars = dict(
        db.execute(
            select(models.Rating.to_user_id, models.Rating.stars)
            .where(models.Rating.from_user_id == user.id)
            .where(models.Rating.to_user_id.in_(ids))
        ).all()
    )
    members = []
    for m, share in zip(group.memberships, shares):
        rating, count = ratings.get(m.user_id, (None, 0))
        members.append(
            schemas.MemberShare(
                user_id=m.user_id,
                name=m.user.name,
                is_owner=m.user_id == group.owner_id,
                share=share,
                rating=rating,
                ratings_count=count,
                my_stars=my_stars.get(m.user_id),
            )
        )

    # Новые сообщения — чужие и новее того, до которого user уже дочитал
    unread = 0
    me = find_membership(group, user.id)
    if me is not None:
        unread = db.scalar(
            select(func.count())
            .select_from(models.Message)
            .where(models.Message.group_id == group.id)
            .where(models.Message.id > me.chat_read_id)
            .where(models.Message.user_id != user.id)
        )

    return schemas.GroupOut(
        id=group.id,
        name=group.name,
        service_name=group.service_name,
        total_price=group.total_price,
        currency=group.currency,
        billing_day=group.billing_day,
        max_members=group.max_members,
        owner_id=group.owner_id,
        members_count=len(members),
        members=members,
        unread_messages=unread,
    )


def payment_to_schema(payment: models.Payment) -> schemas.PaymentOut:
    return schemas.PaymentOut(
        id=payment.id,
        group_id=payment.group_id,
        service_name=payment.group.service_name,
        user_id=payment.user_id,
        user_name=payment.user.name,
        period=payment.period,
        amount=payment.amount,
        due_date=payment.due_date,
        status=payment.status,
        # «Сегодня» — по времени Казахстана, а не по часам сервера (UTC)
        is_overdue=payment.status == models.PAYMENT_PENDING and payment.due_date < today_kz(),
        method=payment.method,
        paid_at=payment.paid_at,
        owner_name=payment.group.owner.name,
        owner_phone=payment.group.owner.phone,
        # Напоминали сегодня — и было куда: у человека есть Telegram или почта
        reminded_today=payment.reminded_on == today_kz()
        and bool(payment.user.telegram_id or payment.user.email),
    )


REPLY_PREVIEW = 200  # сколько первых символов исходного сообщения показываем в цитате


def reply_to_schema(db: Session, model, reply_to_id: int | None) -> schemas.ReplyOut | None:
    """
    Цитата в ответе: кто написал исходное сообщение и его начало. model — models.Message
    (чат группы) или models.DirectMessage (личный чат). Исходное удалили — None.
    """
    # db.get сначала ищет среди уже загруженного: обычно отвечают на соседние сообщения,
    # и лишнего запроса к базе нет
    original = db.get(model, reply_to_id) if reply_to_id is not None else None
    if original is None:
        return None
    if model is models.Message:
        author_id, invite = original.user_id, False
    else:
        author_id, invite = original.from_user_id, original.invite_group_id is not None
    return schemas.ReplyOut(
        id=original.id,
        user_id=author_id,
        user_name=db.get(models.User, author_id).name,
        text=original.text[:REPLY_PREVIEW],
        invite=invite,
    )


def message_to_schema(db: Session, message: models.Message) -> schemas.MessageOut:
    return schemas.MessageOut(
        id=message.id,
        user_id=message.user_id,
        user_name=message.user.name,
        text=message.text,
        # В базе время UTC без часового пояса. Отдаём его с поясом (и без долей секунды):
        # тогда приложение покажет время по часам телефона
        created_at=message.created_at.replace(microsecond=0, tzinfo=timezone.utc),
        edited=message.edited_at is not None,
        reply_to_id=message.reply_to_id,
        reply_to=reply_to_schema(db, models.Message, message.reply_to_id),
    )


def message_not_found() -> HTTPException:
    return HTTPException(
        status.HTTP_404_NOT_FOUND,
        tr("Сообщение не найдено", "Хабарлама табылмады", "Message not found"),
    )


def reply_not_found() -> HTTPException:
    return HTTPException(
        status.HTTP_404_NOT_FOUND,
        tr(
            "Сообщение, на которое вы отвечаете, не найдено",
            "Жауап беріп отырған хабарлама табылмады",
            "The message you're replying to wasn't found",
        ),
    )


def find_group_message(db: Session, group: models.SubscriptionGroup, message_id: int) -> models.Message:
    """Сообщение из чата этой группы. Нет такого (или оно из другой группы) — 404."""
    message = db.get(models.Message, message_id)
    if message is None or message.group_id != group.id:
        raise message_not_found()
    return message


def change_text(message: models.Message | models.DirectMessage, text: str) -> None:
    """Новый текст сообщения. Если он и правда другой — запоминаем, когда изменили."""
    if text != message.text:
        message.text = text
        message.edited_at = utcnow()


# ---------- Поиск людей и личные чаты: вспомогательные функции ----------

LISTINGS_LIMIT = 200  # сколько самых новых анкет отдаём в ленту


def invitation_for(group: models.SubscriptionGroup) -> schemas.InvitationOut:
    """Что за группа — для приглашения и анкеты: цена, доля новичка, свободные места."""
    count = len(group.memberships)
    return schemas.InvitationOut(
        group_name=group.name,
        service_name=group.service_name,
        owner_name=group.owner.name,
        total_price=group.total_price,
        # Новичок встанет в группе последним, а у последнего доля самая маленькая
        share=split_price(group.total_price, count + 1)[-1],
        billing_day=group.billing_day,
        members_count=count,
        max_members=group.max_members,
    )


def is_full(group: models.SubscriptionGroup | None) -> bool:
    """В группе больше нет мест. None — анкета «ищу группу», у неё группы нет."""
    return group is not None and len(group.memberships) >= group.max_members


def no_free_places() -> HTTPException:
    return HTTPException(
        status.HTTP_400_BAD_REQUEST,
        tr("В группе нет свободных мест", "Топта бос орын жоқ", "The group has no free places"),
    )


def person_not_found() -> HTTPException:
    return HTTPException(
        status.HTTP_404_NOT_FOUND, tr("Человек не найден", "Адам табылмады", "Person not found")
    )


def blocked_ids(db: Session, user: models.User) -> set[int]:
    """С кем у человека блокировка — в любую сторону: он заблокировал или заблокировали его."""
    rows = db.execute(
        select(models.Block.user_id, models.Block.blocked_user_id).where(
            or_(models.Block.user_id == user.id, models.Block.blocked_user_id == user.id)
        )
    ).all()
    return {blocked if who == user.id else who for who, blocked in rows}


def block_owners(db: Session, user: models.User, other: models.User) -> set[int]:
    """Кто из двоих кого заблокировал: id заблокировавших. Пусто — блокировки нет."""
    return set(
        db.scalars(
            select(models.Block.user_id).where(
                or_(
                    and_(models.Block.user_id == user.id, models.Block.blocked_user_id == other.id),
                    and_(models.Block.user_id == other.id, models.Block.blocked_user_id == user.id),
                )
            )
        ).all()
    )


def between(user_id: int, other_id: int):
    """Условие для запроса: личные сообщения этих двух людей — в обе стороны."""
    return or_(
        and_(models.DirectMessage.from_user_id == user_id, models.DirectMessage.to_user_id == other_id),
        and_(models.DirectMessage.from_user_id == other_id, models.DirectMessage.to_user_id == user_id),
    )


def chat_partner(db: Session, user: models.User, user_id: int) -> models.User:
    """
    С кем переписываемся. Написать первым можно автору анкеты (или по номеру телефона —
    POST /chats/by-phone), а дальше — тому, с кем уже есть переписка. Остальным — 404:
    так нельзя писать кому угодно, перебирая id.
    """
    if user_id == user.id:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            tr("Это вы", "Бұл — сіз", "That's you"),
        )
    other = db.get(models.User, user_id)
    if other is None:
        raise person_not_found()
    has_listing = db.scalar(select(models.Listing.id).where(models.Listing.user_id == other.id).limit(1))
    talked = db.scalar(select(models.DirectMessage.id).where(between(user.id, other.id)).limit(1))
    if has_listing is None and talked is None:
        raise person_not_found()
    return other


def check_can_write(db: Session, user: models.User, other: models.User) -> None:
    """Писать нельзя, если кто-то из двоих заблокировал другого."""
    blockers = block_owners(db, user, other)
    if user.id in blockers:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            tr(
                "Вы заблокировали этого человека — разблокируйте, чтобы написать",
                "Сіз бұл адамды бұғаттадыңыз — жазу үшін бұғаттан шығарыңыз",
                "You blocked this person — unblock them to write",
            ),
        )
    if blockers:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            tr(
                "Этот человек не принимает от вас сообщения",
                "Бұл адам сізден хабарлама қабылдамайды",
                "This person doesn't accept messages from you",
            ),
        )


def listing_to_schema(
    listing: models.Listing, user: models.User, ratings: dict[int, tuple[float, int]]
) -> schemas.ListingOut:
    rating, count = ratings.get(listing.user_id, (None, 0))
    return schemas.ListingOut(
        id=listing.id,
        kind=listing.kind,
        service_name=listing.service_name,
        text=listing.text,
        created_at=listing.created_at.replace(microsecond=0, tzinfo=timezone.utc),
        mine=listing.user_id == user.id,
        user_id=listing.user_id,
        user_name=listing.user.name,
        rating=rating,
        ratings_count=count,
        group_id=listing.group_id,
        group=invitation_for(listing.group) if listing.group else None,
    )


def direct_message_to_schema(
    db: Session, message: models.DirectMessage, user: models.User
) -> schemas.DirectMessageOut:
    invitation = None
    joined = False
    if message.invite_group_id is not None:
        group = db.get(models.SubscriptionGroup, message.invite_group_id)
        # Приглашение работает, пока группа есть и пригласивший — её владелец
        if group is not None and group.owner_id == message.from_user_id:
            invitation = invitation_for(group)
            joined = find_membership(group, message.to_user_id) is not None
    return schemas.DirectMessageOut(
        id=message.id,
        from_me=message.from_user_id == user.id,
        text=message.text,
        created_at=message.created_at.replace(microsecond=0, tzinfo=timezone.utc),
        edited=message.edited_at is not None,
        reply_to_id=message.reply_to_id,
        reply_to=reply_to_schema(db, models.DirectMessage, message.reply_to_id),
        invite_group_id=message.invite_group_id,
        invitation=invitation,
        joined=joined,
    )


# Бот — получателю личного сообщения. url ведёт прямо в переписку
DIRECT_MESSAGES = {
    "message": (
        "SubShare: {name} пишет вам: «{text}». Ответить: {url}",
        "SubShare: {name} сізге жазды: «{text}». Жауап беру: {url}",
        "SubShare: {name} wrote to you: “{text}”. Reply: {url}",
    ),
    "invite": (
        "SubShare: {name} приглашает вас в группу «{group}». Посмотреть: {url}",
        "SubShare: {name} сізді «{group}» тобына шақырады. Қарау: {url}",
        "SubShare: {name} invites you to the group “{group}”. Take a look: {url}",
    ),
}


def notify_direct(
    tasks: BackgroundTasks,
    db: Session,
    message: models.DirectMessage,
    sender: models.User,
    recipient: models.User,
    group: models.SubscriptionGroup | None = None,
) -> None:
    """
    Пишем в Telegram о новом личном сообщении — только о первом непрочитанном: пока человек
    не откроет переписку, бот больше не пишет. Без Telegram не пишем совсем: письма бережём
    для кодов входа (Gmail — 100 писем в день).
    """
    unread_before = db.scalar(
        select(func.count())
        .select_from(models.DirectMessage)
        .where(models.DirectMessage.from_user_id == sender.id)
        .where(models.DirectMessage.to_user_id == recipient.id)
        .where(models.DirectMessage.is_read.is_(False))
        .where(models.DirectMessage.id != message.id)
    )
    if unread_before:
        return
    preview = message.text if len(message.text) <= 100 else message.text[:100] + "…"
    text = tr(*DIRECT_MESSAGES["invite" if group else "message"], lang=recipient.language).format(
        name=sender.name,
        text=preview,
        group=group.name if group else "",
        url=f"{APP_URL}/app/chat/{sender.id}",
    )
    send_to(tasks, recipient, text)  # без темы письма — только в Telegram


# Причины жалоб — для сообщения команде
REPORT_REASONS = {
    "fraud": ("мошенничество", "алаяқтық", "fraud"),
    "spam": ("спам или реклама", "спам немесе жарнама", "spam or ads"),
    "rude": ("грубость", "дөрекілік", "rudeness"),
    "other": ("другое", "басқа", "other"),
}


def report_to_schema(db: Session, report: models.Report) -> schemas.ReportOut:
    # Анкету могли уже удалить — тогда и кнопки «Удалить анкету» нет
    listing_alive = (
        report.listing_id is not None and db.get(models.Listing, report.listing_id) is not None
    )
    return schemas.ReportOut(
        id=report.id,
        from_name=report.from_user.name,
        user_id=report.user_id,
        user_name=report.user.name,
        user_phone=report.user.phone,
        reason=report.reason,
        details=report.details,
        listing_id=report.listing_id if listing_alive else None,
        resolved=report.resolved,
        created_at=report.created_at.replace(microsecond=0, tzinfo=timezone.utc),
    )


# ---------- Служебное ----------


@app.get("/", tags=["Служебное"], summary="Проверка, что сервер работает")
def root():
    return {"app": "SubShare API", "status": "ok", "docs": "/docs"}


@app.post(
    "/telegram/webhook",
    tags=["Служебное"],
    summary="Сообщения боту (их присылает Telegram)",
    description=(
        "Сюда Telegram присылает всё, что люди пишут боту. Ответ бота возвращаем прямо "
        "в ответе на запрос. Без секрета Telegram (заголовок X-Telegram-Bot-Api-Secret-Token) — 403."
    ),
)
def telegram_webhook(
    update_data: dict,
    x_telegram_bot_api_secret_token: str = Header(""),
    db: Session = Depends(get_db),
):
    if not telegram.BOT_TOKEN or not hmac.compare_digest(
        x_telegram_bot_api_secret_token, telegram.webhook_secret()
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, tr("Нет доступа", "Рұқсат жоқ", "Access denied"))

    message = update_data.get("message") or {}
    telegram_id = (message.get("from") or {}).get("id")
    if not telegram_id:
        return {}  # не сообщение от человека (например, бота добавили в чат) — молчим

    # Язык ответа: тот, что человек выбрал в SubShare, а если он новенький — язык его Telegram
    known = db.scalar(select(models.User).where(models.User.telegram_id == telegram_id))
    lang = known.language if known else (message["from"].get("language_code") or "")[:2]
    lang = lang if lang in LANGUAGES else "ru"

    def reply(ru: str, kk: str, en: str, keyboard: dict | None = None) -> dict:
        return {
            "method": "sendMessage",
            "chat_id": telegram_id,
            "text": tr(ru, kk, en, lang=lang),
            "reply_markup": keyboard or {"remove_keyboard": True},
        }

    if "contact" in message:
        return telegram_contact(db, message["contact"], telegram_id, lang, reply)

    text = message.get("text") or ""
    code = text.removeprefix("/start").strip() if text.startswith("/start") else ""
    request = find_login_request(db, code) if code else None
    if request is None or request.user_id is not None:
        if code:
            return reply(
                f"Ссылка для входа устарела. Начните вход в приложении заново: {APP_URL}",
                f"Кіру сілтемесінің мерзімі өтті. Қосымшада қайта бастаңыз: {APP_URL}",
                f"This sign-in link has expired. Please start again in the app: {APP_URL}",
            )
        return reply(
            f"Это бот SubShare. Чтобы войти, нажмите «Войти через Telegram» в приложении: {APP_URL}",
            f"Бұл — SubShare боты. Кіру үшін қосымшада «Telegram арқылы кіру» батырмасын басыңыз: {APP_URL}",
            f"This is the SubShare bot. To sign in, tap “Sign in with Telegram” in the app: {APP_URL}",
        )

    request.telegram_id = telegram_id  # ждём номер именно от этого человека
    db.commit()
    button = tr("📱 Поделиться номером", "📱 Нөмірмен бөлісу", "📱 Share phone number", lang=lang)
    return reply(
        "Вход в SubShare. Нажмите кнопку ниже, чтобы поделиться номером телефона, — "
        "бот пришлёт код для входа. Если вход начали не вы — ничего не нажимайте.",
        "SubShare-ге кіру. Телефон нөміріңізбен бөлісу үшін төмендегі батырманы басыңыз — "
        "бот кіру кодын жібереді. Кіруді сіз бастамасаңыз — ештеңе баспаңыз.",
        "Signing in to SubShare. Tap the button below to share your phone number — "
        "the bot will send you a sign-in code. If you didn't start this, don't tap anything.",
        {
            "keyboard": [[{"text": button, "request_contact": True}]],
            "resize_keyboard": True,
            "one_time_keyboard": True,
        },
    )


def telegram_contact(db: Session, contact: dict, telegram_id: int, lang: str, reply) -> dict:
    """Человек поделился номером в боте — подтверждаем вход, начатый в приложении."""
    # Можно прислать и чужой контакт — принимаем только свой: его номер проверил сам Telegram
    if contact.get("user_id") != telegram_id:
        return reply(
            "Отправьте свой номер кнопкой «Поделиться номером»",
            "Өз нөміріңізді «Нөмірмен бөлісу» батырмасымен жіберіңіз",
            "Please send your own number with the “Share phone number” button",
        )
    phone = normalize_phone(contact.get("phone_number") or "")
    if phone is None:
        return reply(
            "SubShare пока работает только с номерами +7",
            "SubShare әзірге тек +7 нөмірлерімен жұмыс істейді",
            "SubShare only supports +7 phone numbers for now",
        )
    request = db.scalar(
        select(models.LoginRequest)
        .where(models.LoginRequest.telegram_id == telegram_id)
        .where(models.LoginRequest.user_id.is_(None))
        .where(models.LoginRequest.expires_at >= utcnow())
        .order_by(models.LoginRequest.id.desc())
    )
    if request is None:
        return reply(
            f"Сначала нажмите «Войти через Telegram» в приложении: {APP_URL}",
            f"Алдымен қосымшада «Telegram арқылы кіру» батырмасын басыңыз: {APP_URL}",
            f"First tap “Sign in with Telegram” in the app: {APP_URL}",
        )

    name = " ".join(filter(None, [contact.get("first_name"), contact.get("last_name")])).strip()
    name = name[:100] or phone
    user = find_user_by_phone(db, phone)
    if user is None:
        user = models.User(phone=phone, name=name, language=lang)
        db.add(user)
    elif user.telegram_id is None:
        # Номер подтверждён впервые. Аккаунт с ним создал владелец группы, когда приглашал,
        # или кто-то при регистрации по почте — а там номер не проверяется: его мог вписать
        # и чужой человек. Теперь аккаунт — хозяина номера: имя из Telegram (поменять можно
        # в профиле), вход по почте отключаем, прежние входы завершаем
        user.name = name
        user.email = None
        user.password_hash = None
        db.execute(delete(models.Token).where(models.Token.user_id == user.id))
    # Этот Telegram мог раньше принадлежать другому номеру (человек сменил номер) — отвязываем
    db.execute(
        update(models.User)
        .where(models.User.telegram_id == telegram_id)
        .where(models.User.phone != phone)
        .values(telegram_id=None)
    )
    user.telegram_id = telegram_id
    db.flush()  # чтобы у нового пользователя появился id
    request.user_id = user.id
    # Ключ входа приложение получит только с этим кодом. Если человек открыл бота по чужой
    # ссылке, код останется у него — и в его аккаунт никто не войдёт
    pin = new_digit_code()
    request.pin_hash = hash_token(pin)
    db.commit()
    answer = reply(
        f"Код для входа в SubShare: <code>{pin}</code>\n\nВведите его в приложении. "
        "Никому не сообщайте этот код — даже если просят от имени SubShare.",
        f"SubShare-ге кіру коды: <code>{pin}</code>\n\nОны қосымшаға енгізіңіз. "
        "Бұл кодты ешкімге айтпаңыз — тіпті SubShare атынан сұраса да.",
        f"Your SubShare sign-in code: <code>{pin}</code>\n\nEnter it in the app. "
        "Don't share this code with anyone, even if they say they're from SubShare.",
    )
    answer["parse_mode"] = "HTML"  # код моноширинным шрифтом: в Telegram его копируют нажатием
    return answer


@app.post(
    "/tasks/daily",
    tags=["Служебное"],
    summary="Ежедневные задачи: счета за месяц и напоминания",
    description=(
        "Вызывается раз в день по расписанию (cron-job.org) с заголовком X-Cron-Secret. "
        "В начале месяца выставляет счета во всех группах, а должникам напоминает "
        "об оплате в Telegram (кто входит по почте — письмом): за день до срока и после "
        "срока каждые 3 дня. Тем, у кого сегодня последний оплаченный день приложения "
        "для Android, напоминает продлить."
    ),
)
def daily_tasks(
    tasks: BackgroundTasks, x_cron_secret: str = Header(""), db: Session = Depends(get_db)
):
    if not CRON_SECRET or not hmac.compare_digest(x_cron_secret, CRON_SECRET):
        raise HTTPException(status.HTTP_403_FORBIDDEN, tr("Нет доступа", "Рұқсат жоқ", "Access denied"))
    today = today_kz()
    period = today.strftime("%Y-%m")

    new_payments = []
    groups = db.scalars(
        select(models.SubscriptionGroup).options(
            selectinload(models.SubscriptionGroup.memberships),
            selectinload(models.SubscriptionGroup.payments),
        )
    ).all()
    for group in groups:
        already = any(p.period == period for p in group.payments)
        # Счета за месяц выставляем один раз и только пока срок оплаты не прошёл:
        # группа, созданная после срока, начнёт получать счета со следующего месяца
        if len(group.memberships) >= 2 and not already and today.day <= group.billing_day:
            new_payments += create_invoices(group, period)
    db.flush()  # новые счета — в базу, чтобы они попали в список ниже

    # Все неоплаченные счета (и только что выставленные) — сразу с плательщиками и владельцами,
    # а не отдельным запросом к базе на каждый счёт
    pending = db.scalars(
        select(models.Payment)
        .where(models.Payment.status == models.PAYMENT_PENDING)
        .options(
            selectinload(models.Payment.user),
            selectinload(models.Payment.group).selectinload(models.SubscriptionGroup.owner),
        )
    ).all()
    reminders = 0
    for payment in pending:
        days_left = (payment.due_date - today).days
        if payment.reminded_on == today:
            continue  # сегодня уже писали: например, задачу запустили второй раз
        if payment in new_payments:
            kind = "new"
        elif days_left == 1:
            kind = "tomorrow"
        elif days_left < 0 and -days_left % 3 == 1:  # на 1-й, 4-й, 7-й… день просрочки
            kind = "overdue"
        else:
            continue
        payment.reminded_on = today
        sent = notify(tasks, kind, payment)
        if kind != "new":
            reminders += sent

    # Приложение для Android: в последний оплаченный день напоминаем продлить
    app_reminders = 0
    ending = db.scalars(
        select(models.AppPayment)
        .where(models.AppPayment.status != models.APP_PAYMENT_REJECTED)
        .where(models.AppPayment.paid_until == today)
        .options(selectinload(models.AppPayment.user))
    ).all()
    for app_payment in ending:
        person = app_payment.user
        if not KASPI_PHONE or app_payment.reminded_on == today or app_paid_until(db, person) > today:
            continue  # оплата выключена, сегодня уже напоминали или человек уже продлил
        app_payment.reminded_on = today
        app_reminders += app_message(tasks, "renew", person, amount=format_tenge(APP_PRICE))
    db.commit()
    return {"invoices": len(new_payments), "reminders": reminders, "app_reminders": app_reminders}


# ---------- Вход ----------


@app.post(
    "/login/telegram",
    response_model=schemas.TelegramLoginOut,
    tags=["Вход"],
    summary="Начать вход через Telegram",
    description=(
        "Выдаёт секретный код и ссылку на бота. Приложение открывает ссылку, человек "
        "делится в боте номером, бот присылает ему код из 6 цифр, а приложение отправляет "
        "этот код в POST /login/telegram/check."
    ),
)
def telegram_login_start(db: Session = Depends(get_db)):
    if telegram.BOT_TOKEN and not telegram.bot_username:
        telegram.setup(None)  # при запуске сервера Telegram не ответил — спрашиваем имя бота ещё раз
    if not (telegram.BOT_TOKEN and telegram.bot_username):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            tr(
                "Вход через Telegram пока не настроен",
                "Telegram арқылы кіру әлі бапталмаған",
                "Telegram sign-in is not set up yet",
            ),
        )
    # Устаревшие коды больше не нужны — заодно чистим их
    db.execute(delete(models.LoginRequest).where(models.LoginRequest.expires_at < utcnow()))
    code = new_token()
    db.add(models.LoginRequest(code_hash=hash_token(code), expires_at=utcnow() + LOGIN_CODE_TTL))
    db.commit()
    return schemas.TelegramLoginOut(
        code=code,
        url=f"https://t.me/{telegram.bot_username}?start={code}",
        expires_in=int(LOGIN_CODE_TTL.total_seconds()),
    )


@app.post(
    "/login/telegram/check",
    response_model=schemas.AuthOut,
    tags=["Вход"],
    summary="Вход через Telegram: ввести код из бота",
    description=(
        "code — секретный код из POST /login/telegram, pin — 6 цифр, которые бот прислал "
        "человеку. Верно — ключ входа (код одноразовый). Номер в боте ещё не подтвердили "
        "или код неверный — 400; вход устарел или 5 неверных попыток — 410."
    ),
)
def telegram_login_check(data: schemas.TelegramCheckIn, db: Session = Depends(get_db)):
    request = find_login_request(db, data.code)
    if request is None:
        raise HTTPException(
            status.HTTP_410_GONE,
            tr(
                "Вход устарел — начните заново",
                "Кіру мерзімі өтті — қайта бастаңыз",
                "This sign-in has expired — please start again",
            ),
        )
    if request.pin_hash is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            tr(
                "Сначала поделитесь номером в боте — он пришлёт код",
                "Алдымен боттағы нөміріңізбен бөлісіңіз — ол код жібереді",
                "First share your phone number in the bot — it will send you the code",
            ),
        )
    if not hmac.compare_digest(request.pin_hash, hash_token(data.pin)):
        # Ошибиться можно только несколько раз — иначе 6 цифр можно было бы подобрать перебором
        request.attempts += 1
        if request.attempts >= CODE_ATTEMPTS:
            db.delete(request)
            db.commit()
            raise HTTPException(
                status.HTTP_410_GONE,
                tr(
                    "Слишком много неверных попыток — начните вход заново",
                    "Қате әрекеттер тым көп — кіруді қайта бастаңыз",
                    "Too many wrong attempts — please start signing in again",
                ),
            )
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, tr("Неверный код", "Код қате", "Wrong code"))
    user = db.get(models.User, request.user_id)
    db.delete(request)
    return issue_token(db, user)  # здесь же db.commit()


@app.post(
    "/login",
    response_model=schemas.AuthOut,
    tags=["Вход"],
    summary="Войти по паролю (только демо)",
    description=(
        "Пароль есть только у демо-пользователей из seed.py — так удобно проверять API "
        "на своём компьютере без Telegram. Каждый вход выдаёт новый ключ."
    ),
)
def login(data: schemas.LoginIn, db: Session = Depends(get_db)):
    user = find_user_by_phone(db, data.phone)
    if user is None or user.password_hash is None or not check_password(
        data.password, user.password_hash
    ):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            tr("Неверный номер или пароль", "Нөмір немесе құпиясөз қате", "Wrong phone number or password"),
        )
    return issue_token(db, user)


@app.post(
    "/register/email",
    response_model=schemas.EmailCodeOut,
    tags=["Вход"],
    summary="Регистрация по почте: прислать код",
    description=(
        "Проверяет, что почта и номер свободны, и присылает на почту код из 6 цифр. "
        "Аккаунт появится после POST /register/email/confirm. Новый код — не чаще раза в минуту (429)."
    ),
)
def email_register_start(data: schemas.EmailRegisterIn, db: Session = Depends(get_db)):
    email = normalize_email(data.email)
    check_email_and_phone_free(db, email, data.phone)
    return send_email_code(
        db,
        email,
        "register",
        name=data.name,
        phone=data.phone,
        password_hash=hash_password(data.password),
    )


@app.post(
    "/register/email/confirm",
    response_model=schemas.AuthOut,
    status_code=status.HTTP_201_CREATED,
    tags=["Вход"],
    summary="Регистрация по почте: ввести код",
    description="Код верный — создаёт аккаунт и выдаёт ключ входа. Неверный — 400, устарел — 410.",
)
def email_register_confirm(data: schemas.EmailCodeIn, db: Session = Depends(get_db)):
    email = normalize_email(data.email)
    request = check_email_code(db, email, "register", data.code)
    # Пока человек ждал письмо, почту или номер мог занять кто-то другой
    check_email_and_phone_free(db, email, request.phone)
    user = models.User(
        name=request.name,
        phone=request.phone,
        email=email,
        password_hash=request.password_hash,
        language=current_language.get(),
    )
    db.add(user)
    db.delete(request)
    db.flush()  # чтобы у пользователя появился id
    return issue_token(db, user)


@app.post(
    "/login/email",
    response_model=schemas.AuthOut,
    tags=["Вход"],
    summary="Войти по почте и паролю",
    description="Для тех, кто зарегистрировался по почте. Каждый вход выдаёт новый ключ.",
)
def email_login(data: schemas.EmailLoginIn, db: Session = Depends(get_db)):
    user = find_user_by_email(db, normalize_email(data.email))
    if user is None or user.password_hash is None or not check_password(
        data.password, user.password_hash
    ):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            tr("Неверная почта или пароль", "Пошта немесе құпиясөз қате", "Wrong email or password"),
        )
    return issue_token(db, user)


def no_account_with_email() -> HTTPException:
    return HTTPException(
        status.HTTP_404_NOT_FOUND,
        tr("Аккаунта с такой почтой нет", "Мұндай поштамен аккаунт жоқ", "There's no account with this email"),
    )


@app.post(
    "/password/forgot",
    response_model=schemas.EmailCodeOut,
    tags=["Вход"],
    summary="Забыли пароль: прислать код на почту",
    description="Новый код — не чаще раза в минуту (429). Пароль меняется в POST /password/reset.",
)
def password_forgot(data: schemas.EmailIn, db: Session = Depends(get_db)):
    email = normalize_email(data.email)
    if find_user_by_email(db, email) is None:
        raise no_account_with_email()
    return send_email_code(db, email, "reset")


@app.post(
    "/password/reset",
    response_model=schemas.AuthOut,
    tags=["Вход"],
    summary="Забыли пароль: ввести код и новый пароль",
    description=(
        "Код верный — меняет пароль, завершает вход на всех устройствах (старый пароль мог "
        "узнать кто-то чужой) и выдаёт новый ключ входа."
    ),
)
def password_reset(data: schemas.PasswordResetIn, db: Session = Depends(get_db)):
    email = normalize_email(data.email)
    request = check_email_code(db, email, "reset", data.code)
    db.delete(request)
    user = find_user_by_email(db, email)
    if user is None:  # аккаунт успели удалить, пока шло письмо
        db.commit()
        raise no_account_with_email()
    user.password_hash = hash_password(data.password)
    db.execute(delete(models.Token).where(models.Token.user_id == user.id))
    return issue_token(db, user)


@app.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Вход"],
    summary="Выйти из аккаунта",
    description="Удаляет ключ входа, с которым пришёл запрос. На других устройствах вход сохранится.",
)
def logout(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
):
    db.delete(find_token(db, credentials))
    db.commit()


# ---------- Мой профиль ----------

# Списка всех пользователей (GET /users) нарочно нет: он показывал бы имена и телефоны
# всех людей в SubShare. Каждый видит только свой профиль — GET /me.


@app.get("/me", response_model=schemas.UserOut, tags=["Профиль"], summary="Мой профиль")
def get_me(user: models.User = Depends(get_current_user)):
    return user


@app.patch("/me", response_model=schemas.UserOut, tags=["Профиль"], summary="Изменить имя или язык")
def update_me(
    data: schemas.UserUpdate,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return user


@app.delete(
    "/me",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Профиль"],
    summary="Удалить мой аккаунт",
    description=(
        "Удаляет аккаунт насовсем: мои группы (вместе с их участниками, счетами и чатом), "
        "моё участие в чужих группах, мои счета, сообщения в чатах, оценки (и мои, и мне), "
        "отметки об оплате приложения, анкеты, отзывы, личные сообщения, блокировки и жалобы "
        "(и мои, и на меня) и все ключи входа."
    ),
)
def delete_me(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    for group in db.scalars(
        select(models.SubscriptionGroup).where(models.SubscriptionGroup.owner_id == user.id)
    ).all():
        db.delete(group)
    db.flush()
    tables = (
        models.Payment, models.Membership, models.Token, models.LoginRequest, models.Message,
        models.AppPayment, models.Listing, models.Feedback,
    )
    for table in tables:
        db.execute(delete(table).where(table.user_id == user.id))
    # Личные сообщения, блокировки и жалобы — и от человека, и ему
    db.execute(
        delete(models.DirectMessage).where(
            or_(models.DirectMessage.from_user_id == user.id, models.DirectMessage.to_user_id == user.id)
        )
    )
    db.execute(
        delete(models.Block).where(
            or_(models.Block.user_id == user.id, models.Block.blocked_user_id == user.id)
        )
    )
    db.execute(
        delete(models.Report).where(
            or_(models.Report.from_user_id == user.id, models.Report.user_id == user.id)
        )
    )
    db.execute(
        delete(models.Rating).where(
            or_(models.Rating.from_user_id == user.id, models.Rating.to_user_id == user.id)
        )
    )
    if user.email:
        db.execute(delete(models.EmailCode).where(models.EmailCode.email == user.email))
    db.execute(delete(models.User).where(models.User.id == user.id))
    db.commit()


@app.get(
    "/me/groups",
    response_model=list[schemas.GroupOut],
    tags=["Профиль"],
    summary="Мои группы",
)
def my_groups(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    groups = db.scalars(
        select(models.SubscriptionGroup)
        .join(models.Membership)
        .where(models.Membership.user_id == user.id)
        .order_by(models.SubscriptionGroup.id)
    ).all()
    return [group_to_schema(db, g, user) for g in groups]


@app.get(
    "/me/debts",
    response_model=list[schemas.PaymentOut],
    tags=["Профиль"],
    summary="Что я ещё должен оплатить (во всех группах)",
    description="И неоплаченные счета, и переводы, которые ещё не подтвердил владелец.",
)
def my_debts(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    payments = db.scalars(
        select(models.Payment)
        .where(models.Payment.user_id == user.id)
        .where(models.Payment.status.in_([models.PAYMENT_PENDING, models.PAYMENT_SENT]))
        .order_by(models.Payment.due_date)
    ).all()
    return [payment_to_schema(p) for p in payments]


@app.get(
    "/me/rating",
    response_model=schemas.RatingOut,
    tags=["Профиль"],
    summary="Мой рейтинг: средняя оценка от участников моих групп",
)
def my_rating(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    rating, count = average_ratings(db, [user.id]).get(user.id, (None, 0))
    return schemas.RatingOut(rating=rating, ratings_count=count)


# ---------- Группы подписок ----------


@app.post(
    "/groups",
    response_model=schemas.GroupOut,
    status_code=status.HTTP_201_CREATED,
    tags=["Группы"],
    summary="Создать группу подписки",
)
def create_group(
    data: schemas.GroupCreate,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Владелец — тот, кто создаёт группу. Он же автоматически первый участник.
    group = models.SubscriptionGroup(**data.model_dump(), owner_id=user.id)
    group.memberships.append(models.Membership(user_id=user.id))
    db.add(group)
    db.commit()
    db.refresh(group)
    return group_to_schema(db, group, user)


@app.get(
    "/groups/{group_id}",
    response_model=schemas.GroupOut,
    tags=["Группы"],
    summary="Информация о группе и доля каждого участника",
)
def get_group(
    group_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return group_to_schema(db, get_my_group(db, group_id, user), user)


@app.patch(
    "/groups/{group_id}",
    response_model=schemas.GroupOut,
    tags=["Группы"],
    summary="Изменить группу (цена, день оплаты, лимит участников)",
    description=(
        "Меняет только переданные поля. Уже выставленные счета НЕ пересчитываются: "
        "их сумма зафиксирована в момент начисления. Новая цена влияет только на "
        "будущие начисления и на текущие доли участников."
    ),
)
def update_group(
    group_id: int,
    data: schemas.GroupUpdate,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    group = get_my_group(db, group_id, user)
    check_owner(group, user)
    # exclude_unset=True — берём только те поля, которые реально прислали в запросе.
    changes = data.model_dump(exclude_unset=True)

    # Нельзя сделать лимит меньше, чем уже есть участников в группе.
    new_max = changes.get("max_members")
    count = len(group.memberships)
    if new_max is not None and new_max < count:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            tr(
                f"В группе уже {count} участников — лимит не может быть меньше",
                f"Топта {count} қатысушы бар — шек одан аз бола алмайды",
                f"The group already has {count} members — the limit can't be lower",
            ),
        )

    for field, value in changes.items():
        setattr(group, field, value)
    # Анкета группы в «Поиске людей» показывает тот же сервис, что и группа
    for listing in group.listings:
        listing.service_name = group.service_name
    db.commit()
    db.refresh(group)
    return group_to_schema(db, group, user)


# Добавлять участника по id нарочно нельзя: так владелец мог бы, перебирая номера id,
# добавить в свою группу кого угодно. Друга добавляют только по номеру телефона.


@app.post(
    "/groups/{group_id}/invite",
    response_model=schemas.GroupOut,
    tags=["Группы"],
    summary="Добавить участника по номеру телефона",
    description=(
        "Так владелец добавляет друга: по имени и номеру. Если человека с таким номером "
        "ещё нет в SubShare, для него создаётся аккаунт — друг получит его, когда сам "
        "войдёт через Telegram с этим номером."
    ),
)
def invite_member(
    group_id: int,
    data: schemas.InviteIn,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    group = get_my_group(db, group_id, user)
    check_owner(group, user)
    friend = find_user_by_phone(db, data.phone)
    if friend is None:
        friend = models.User(name=data.name, phone=data.phone, language=user.language)
        db.add(friend)
        db.flush()  # чтобы у нового пользователя появился id
    # Если добавить нельзя (группа полная или он уже в ней), здесь будет ошибка,
    # и новый пользователь не сохранится: db.commit() ниже не выполнится.
    add_member_to_group(db, group, friend.id)
    db.commit()
    db.refresh(group)
    return group_to_schema(db, group, user)


@app.post(
    "/groups/{group_id}/invite-link",
    response_model=schemas.InviteLinkOut,
    tags=["Группы"],
    summary="Ссылка-приглашение в группу (владелец)",
    description=(
        "Ссылку владелец отправляет в общий чат: кто откроет её и войдёт в SubShare, "
        "вступит в группу сам — вводить номер каждого не нужно. С ?reset=true делается "
        "новая ссылка, а старая перестаёт работать (например, если её переслали чужим)."
    ),
)
def get_invite_link(
    group_id: int,
    reset: bool = False,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    group = get_my_group(db, group_id, user)
    check_owner(group, user)
    if group.invite_code is None or reset:
        group.invite_code = new_invite_code()
        db.commit()
    return invite_link_out(group)


@app.get(
    "/join/{code}",
    response_model=schemas.InvitationOut,
    tags=["Группы"],
    summary="Приглашение по ссылке: что за группа",
    description="Работает без входа: человек видит, куда его зовут и сколько платить, ещё до регистрации.",
)
def get_invitation(code: str, db: Session = Depends(get_db)):
    return invitation_for(find_group_by_invite(db, code))


@app.post(
    "/join/{code}",
    response_model=schemas.GroupOut,
    tags=["Группы"],
    summary="Вступить в группу по ссылке-приглашению",
    description="Если вы уже в группе — просто вернёт её. Владелец получит сообщение в Telegram.",
)
def join_by_link(
    code: str,
    tasks: BackgroundTasks,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    group = find_group_by_invite(db, code)
    if find_membership(group, user.id) is None:
        add_member_to_group(db, group, user.id)  # группа полная — ошибка 400
        db.commit()
        db.refresh(group)
        # По ссылке может вступить и тот, кому её переслали, — владелец должен об этом знать
        owner = group.owner
        text = tr(
            "SubShare: в группе «{group}» новый участник — {name} (по ссылке-приглашению). "
            "Если это не ваш знакомый, уберите участника из группы и сделайте новую ссылку.",
            "SubShare: «{group}» тобында жаңа қатысушы — {name} (шақыру сілтемесі арқылы). "
            "Егер бұл таныс адам болмаса, оны топтан шығарып, жаңа сілтеме жасаңыз.",
            "SubShare: {name} joined your group “{group}” with the invite link. "
            "If you don't know them, remove them from the group and make a new link.",
            lang=owner.language,
        ).format(group=group.name, name=user.name)
        send_to(tasks, owner, text)
    return group_to_schema(db, group, user)


@app.delete(
    "/groups/{group_id}/members/{user_id}",
    response_model=schemas.GroupOut,
    tags=["Группы"],
    summary="Выйти из группы или убрать участника",
    description="Выйти может сам участник, а убрать другого участника — только владелец группы.",
)
def leave_group(
    group_id: int,
    user_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    group = get_my_group(db, group_id, user)
    if user_id != user.id:
        check_owner(group, user)  # убрать другого человека может только владелец
    if user_id == group.owner_id:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            tr(
                "Владелец не может выйти из своей группы",
                "Иесі өз тобынан шыға алмайды",
                "The owner can't leave their own group",
            ),
        )
    membership = find_membership(group, user_id)
    if membership is None:
        raise not_a_member()

    # Уже созданные начисления (история платежей) и сообщения в чате при выходе сохраняются.
    group.memberships.remove(membership)
    db.commit()
    db.refresh(group)
    return group_to_schema(db, group, user)


@app.delete(
    "/groups/{group_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Группы"],
    summary="Удалить группу",
    description="Удаляет группу вместе со списком участников и историей платежей.",
)
def delete_group(
    group_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    group = get_my_group(db, group_id, user)
    check_owner(group, user)
    db.delete(group)
    db.commit()


# ---------- Платежи ----------


@app.post(
    "/groups/{group_id}/payments/{period}",
    response_model=schemas.PeriodStatus,
    tags=["Платежи"],
    summary="Выставить участникам счета за месяц",
    description=(
        "Считает долю каждого участника и создаёт начисления за указанный месяц "
        "(формат ГГГГ-ММ). Владельцу начисление не создаётся — он сам платит сервису. "
        "Повторный вызов безопасен: уже созданные начисления не дублируются. "
        "Обычно счета выставляются сами в начале месяца (POST /tasks/daily)."
    ),
)
def create_period_payments(
    group_id: int,
    period: str,
    tasks: BackgroundTasks,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    check_period(period)
    group = get_my_group(db, group_id, user)
    check_owner(group, user)
    if len(group.memberships) < 2:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            tr(
                "Сначала добавьте участников в группу",
                "Алдымен топқа қатысушыларды қосыңыз",
                "Add members to the group first",
            ),
        )
    new_payments = create_invoices(group, period)
    db.flush()  # новые счета — в базу, чтобы узнать их плательщиков (payment.user)
    for payment in new_payments:
        payment.reminded_on = today_kz()  # о счёте пишем сейчас — сегодня больше не напоминаем
        notify(tasks, "new", payment)
    db.commit()
    db.refresh(group)
    return period_status(group_id, period, user, db)


@app.get(
    "/groups/{group_id}/payments/{period}",
    response_model=schemas.PeriodStatus,
    tags=["Платежи"],
    summary="Кто оплатил, а кто ещё должен за месяц",
)
def period_status(
    group_id: int,
    period: str,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    check_period(period)
    group = get_my_group(db, group_id, user)
    payments = sorted(
        (p for p in group.payments if p.period == period), key=lambda p: p.id
    )
    total = sum(p.amount for p in payments)
    collected = sum(p.amount for p in payments if p.status == models.PAYMENT_PAID)
    return schemas.PeriodStatus(
        group_id=group.id,
        service_name=group.service_name,
        period=period,
        total_to_collect=total,
        collected=collected,
        outstanding=total - collected,
        payments=[payment_to_schema(p) for p in payments],
    )


@app.post(
    "/payments/{payment_id}/sent",
    response_model=schemas.PaymentOut,
    tags=["Платежи"],
    summary="Я перевёл деньги (отмечает плательщик)",
    description=(
        "Участник сам переводит деньги владельцу (например, через Kaspi) и отмечает это здесь. "
        "Владелец получит сообщение в Telegram и подтвердит, что деньги пришли."
    ),
)
def mark_sent(
    payment_id: int,
    tasks: BackgroundTasks,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    payment = get_payment(db, payment_id, user)
    if payment.user_id != user.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            tr(
                "Отметить перевод может только сам плательщик",
                "Аударымды тек төлеушінің өзі белгілей алады",
                "Only the payer can mark this payment as sent",
            ),
        )
    check_not_paid(payment)
    if payment.status == models.PAYMENT_SENT:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            tr(
                "Перевод уже отмечен — ждём подтверждения владельца",
                "Аударым белгіленген — иесінің растауын күтеміз",
                "Already marked as sent — waiting for the owner to confirm",
            ),
        )
    payment.status = models.PAYMENT_SENT
    db.commit()
    notify(tasks, "sent", payment)
    return payment_to_schema(payment)


@app.post(
    "/payments/{payment_id}/pay",
    response_model=schemas.PaymentOut,
    tags=["Платежи"],
    summary="Деньги получены (подтверждает владелец)",
    description=(
        "Владелец группы подтверждает, что получил перевод. Подтвердить можно и без отметки "
        "участника — например, если деньги отдали наличными."
    ),
)
def mark_paid(
    payment_id: int,
    tasks: BackgroundTasks,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    payment = get_payment(db, payment_id, user)
    check_owner(payment.group, user)
    check_not_paid(payment)
    payment.status = models.PAYMENT_PAID
    payment.method = models.PAYMENT_METHOD_MANUAL
    payment.paid_at = utcnow()
    db.commit()
    notify(tasks, "paid", payment)
    return payment_to_schema(payment)


@app.post(
    "/payments/{payment_id}/not-received",
    response_model=schemas.PaymentOut,
    tags=["Платежи"],
    summary="Перевод не пришёл (отмечает владелец)",
    description="Возвращает отмеченный участником перевод в «не оплачено» и сообщает ему об этом.",
)
def mark_not_received(
    payment_id: int,
    tasks: BackgroundTasks,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    payment = get_payment(db, payment_id, user)
    check_owner(payment.group, user)
    if payment.status != models.PAYMENT_SENT:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            tr(
                "Участник ещё не отметил этот перевод",
                "Қатысушы бұл аударымды әлі белгілемеген",
                "The member hasn't marked this payment as sent",
            ),
        )
    payment.status = models.PAYMENT_PENDING
    db.commit()
    notify(tasks, "not_received", payment)
    return payment_to_schema(payment)


@app.post(
    "/payments/{payment_id}/remind",
    response_model=schemas.PaymentOut,
    tags=["Платежи"],
    summary="Напомнить участнику об оплате (владелец)",
    description=(
        "Бот напомнит участнику в Telegram, а если он входит по почте — придёт письмо. "
        "По одному счёту — не чаще раза в день (вместе с напоминаниями по расписанию)."
    ),
)
def remind_payment(
    payment_id: int,
    tasks: BackgroundTasks,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    payment = get_payment(db, payment_id, user)
    check_owner(payment.group, user)
    if payment.status != models.PAYMENT_PENDING:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            tr(
                "Напомнить можно только о счёте, который ещё не оплачен",
                "Тек әлі төленбеген шот туралы еске салуға болады",
                "You can only send a reminder about an unpaid bill",
            ),
        )
    if not (payment.user.telegram_id or payment.user.email):
        name = payment.user.name
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            tr(
                f"{name} пока не пользуется SubShare — бот не знает, куда написать. Напомните лично",
                f"{name} әлі SubShare-ді пайдаланбайды — бот қайда жазарын білмейді. Өзіңіз еске салыңыз",
                f"{name} isn't using SubShare yet, so the bot can't reach them. Remind them yourself",
            ),
        )
    today = today_kz()
    if payment.reminded_on == today:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            tr(
                "Сегодня уже напоминали — снова можно будет завтра",
                "Бүгін еске салынды — ертең қайта болады",
                "A reminder was already sent today — try again tomorrow",
            ),
        )
    payment.reminded_on = today
    db.commit()
    notify(tasks, "remind", payment)
    return payment_to_schema(payment)


# ---------- Чат группы ----------


@app.get(
    "/groups/{group_id}/messages",
    response_model=schemas.MessagesOut,
    tags=["Чат"],
    summary="Сообщения в чате группы",
    description=(
        f"Последние {CHAT_PAGE} сообщений — от старых к новым. Есть ещё более ранние "
        "(has_more) — их отдаст запрос с параметром before: это id самого старого из уже "
        "полученных сообщений. Заодно отмечает сообщения прочитанными: счётчик новых "
        "(unread_messages у группы) обнуляется. Чат видят только участники группы."
    ),
)
def list_messages(
    group_id: int,
    before: int | None = None,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    group = get_my_group(db, group_id, user)
    query = select(models.Message).where(models.Message.group_id == group.id)
    if before is not None:
        query = query.where(models.Message.id < before)
    # Берём самые новые сообщения — на одно больше, чем отдадим: так видно, есть ли ещё
    newest = db.scalars(
        query.options(selectinload(models.Message.user))
        .order_by(models.Message.id.desc())
        .limit(CHAT_PAGE + 1)
    ).all()
    # Отдаём по порядку — от старых к новым
    messages = [message_to_schema(db, m) for m in reversed(newest[:CHAT_PAGE])]
    pinned = db.scalar(
        select(models.Message)
        .where(models.Message.group_id == group.id)
        .where(models.Message.pinned_at.is_not(None))
        .order_by(models.Message.pinned_at.desc())
        .limit(1)
    )
    pinned_out = message_to_schema(db, pinned) if pinned else None
    # Человек дочитал до последнего сообщения. Условие «меньше» проверяет сама база: если два
    # запроса пришли одновременно, тот, что видел меньше сообщений, не вернёт отметку назад
    last_id = messages[-1].id if messages else 0
    if last_id > find_membership(group, user.id).chat_read_id:
        db.execute(
            update(models.Membership)
            .where(models.Membership.group_id == group.id)
            .where(models.Membership.user_id == user.id)
            .where(models.Membership.chat_read_id < last_id)
            .values(chat_read_id=last_id)
        )
        db.commit()
    return schemas.MessagesOut(messages=messages, has_more=len(newest) > CHAT_PAGE, pinned=pinned_out)


@app.post(
    "/groups/{group_id}/messages",
    response_model=schemas.MessageOut,
    status_code=status.HTTP_201_CREATED,
    tags=["Чат"],
    summary="Написать в чат группы",
    description=(
        "Писать в чат могут все участники группы. Сообщение — до 1000 символов. "
        "reply_to_id — ответ на сообщение этого же чата: в чате над ответом будет цитата."
    ),
)
def send_message(
    group_id: int,
    data: schemas.MessageIn,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    group = get_my_group(db, group_id, user)
    if data.reply_to_id is not None:
        original = db.get(models.Message, data.reply_to_id)
        if original is None or original.group_id != group.id:
            raise reply_not_found()
    message = models.Message(group_id=group.id, user_id=user.id, text=data.text, reply_to_id=data.reply_to_id)
    db.add(message)
    db.flush()  # чтобы у сообщения появились id и время
    result = message_to_schema(db, message)
    db.commit()
    return result


@app.delete(
    "/groups/{group_id}/messages/{message_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Чат"],
    summary="Удалить сообщение из чата",
    description="Своё сообщение может удалить автор, а любое сообщение в группе — её владелец.",
)
def delete_message(
    group_id: int,
    message_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    group = get_my_group(db, group_id, user)
    message = find_group_message(db, group, message_id)
    if message.user_id != user.id:
        check_owner(group, user)  # чужое сообщение может удалить только владелец группы
    db.delete(message)
    db.commit()


@app.patch(
    "/groups/{group_id}/messages/{message_id}",
    response_model=schemas.MessageOut,
    tags=["Чат"],
    summary="Изменить своё сообщение в чате",
    description="Только автор. В чате у сообщения появится пометка «изменено» (поле edited).",
)
def edit_message(
    group_id: int,
    message_id: int,
    data: schemas.MessageEdit,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    group = get_my_group(db, group_id, user)
    message = find_group_message(db, group, message_id)
    # Чужое сообщение не меняет даже владелец группы: он может только удалить его
    if message.user_id != user.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            tr(
                "Изменить можно только своё сообщение",
                "Тек өз хабарламаңызды өзгерте аласыз",
                "You can only edit your own messages",
            ),
        )
    change_text(message, data.text)
    db.commit()
    return message_to_schema(db, message)


@app.post(
    "/groups/{group_id}/messages/{message_id}/pin",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Чат"],
    summary="Закрепить сообщение в чате группы",
    description=(
        "Только владелец группы. Закреплённое сообщение все видят вверху чата (pinned в ответе "
        "GET /groups/{group_id}/messages). Закреплено может быть одно: прежнее открепляется."
    ),
)
def pin_message(
    group_id: int,
    message_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    group = get_my_group(db, group_id, user)
    check_owner(group, user)
    message = find_group_message(db, group, message_id)
    db.execute(
        update(models.Message)
        .where(models.Message.group_id == group.id)
        .where(models.Message.pinned_at.is_not(None))
        .values(pinned_at=None)
    )
    message.pinned_at = utcnow()
    db.commit()


@app.delete(
    "/groups/{group_id}/messages/{message_id}/pin",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Чат"],
    summary="Открепить сообщение в чате группы",
    description="Только владелец группы.",
)
def unpin_message(
    group_id: int,
    message_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    group = get_my_group(db, group_id, user)
    check_owner(group, user)
    find_group_message(db, group, message_id).pinned_at = None
    db.commit()


# ---------- Оценки ----------


@app.put(
    "/groups/{group_id}/members/{user_id}/rating",
    response_model=schemas.GroupOut,
    tags=["Оценки"],
    summary="Оценить участника группы: от 1 до 5 звёзд",
    description=(
        "Ставит участнику своей группы оценку или меняет прежнюю. От одного человека другому — "
        "одна оценка, общая для всех групп. Себя оценить нельзя. Другие участники видят "
        "только среднюю оценку и число оценок — без имён."
    ),
)
def rate_member(
    group_id: int,
    user_id: int,
    data: schemas.RatingIn,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    group = get_my_group(db, group_id, user)
    if find_membership(group, user_id) is None:
        raise not_a_member()
    if user_id == user.id:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            tr("Себя оценить нельзя", "Өзіңізді бағалауға болмайды", "You can't rate yourself"),
        )
    rating = db.scalar(
        select(models.Rating)
        .where(models.Rating.from_user_id == user.id)
        .where(models.Rating.to_user_id == user_id)
    )
    if rating is None:
        db.add(models.Rating(from_user_id=user.id, to_user_id=user_id, stars=data.stars))
    else:
        rating.stars = data.stars  # оценку поменяли — новой не добавляем
    db.commit()
    return group_to_schema(db, group, user)


# ---------- Поиск людей ----------


@app.get(
    "/listings",
    response_model=list[schemas.ListingOut],
    tags=["Поиск людей"],
    summary="Анкеты: кто ищет участников, а кто — группу",
    description=(
        f"Самые новые анкеты (до {LISTINGS_LIMIT}), сначала новые, и все свои (mine) — даже старые. "
        "Чужие анкеты групп без свободных мест и анкеты тех, с кем у вас блокировка, "
        "не показываем. Телефонов в анкетах нет — знакомятся в личном чате."
    ),
)
def list_listings(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    blocked = blocked_ids(db, user)
    query = select(models.Listing).options(
        selectinload(models.Listing.user),
        selectinload(models.Listing.group).selectinload(models.SubscriptionGroup.memberships),
        selectinload(models.Listing.group).selectinload(models.SubscriptionGroup.owner),
    )
    newest = db.scalars(query.order_by(models.Listing.id.desc()).limit(LISTINGS_LIMIT)).all()
    # Свои анкеты — всегда, сколько бы новых ни разместили другие: их меняют и удаляют здесь же
    mine = db.scalars(query.where(models.Listing.user_id == user.id)).all()
    listings = sorted({listing.id: listing for listing in [*newest, *mine]}.values(), key=lambda l: -l.id)
    visible = [
        listing
        for listing in listings
        if listing.user_id == user.id or (listing.user_id not in blocked and not is_full(listing.group))
    ]
    ratings = average_ratings(db, list({listing.user_id for listing in visible}))
    return [listing_to_schema(listing, user, ratings) for listing in visible]


@app.post(
    "/listings",
    response_model=schemas.ListingOut,
    status_code=status.HTTP_201_CREATED,
    tags=["Поиск людей"],
    summary="Разместить анкету",
    description=(
        "offer — «Есть группа — ищу участников»: укажите свою группу (group_id), сервис возьмём "
        "из неё. У группы бывает одна анкета, и в группе должно быть свободное место. "
        "seek — «Ищу группу»: укажите сервис (service_name). Текст — до 300 символов."
    ),
)
def create_listing(
    data: schemas.ListingIn,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    group = None
    if data.kind == models.LISTING_OFFER:
        if data.group_id is None:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, tr("Выберите группу", "Топты таңдаңыз", "Choose a group")
            )
        group = get_my_group(db, data.group_id, user)
        check_owner(group, user)
        if is_full(group):
            raise no_free_places()
        if group.listings:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                tr(
                    "У этой группы уже есть анкета",
                    "Бұл топтың хабарландыруы бар",
                    "This group already has a listing",
                ),
            )
        service_name = group.service_name
    else:
        service_name = data.service_name
        if not service_name:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, tr("Укажите сервис", "Сервисті көрсетіңіз", "Choose a service")
            )
    listing = models.Listing(
        user_id=user.id, kind=data.kind, service_name=service_name, text=data.text, group=group
    )
    db.add(listing)
    db.commit()
    db.refresh(listing)
    return listing_to_schema(listing, user, average_ratings(db, [user.id]))


def my_listing(db: Session, listing_id: int, user: models.User) -> models.Listing:
    """Своя анкета. Чужую (или удалённую) не находим — 404."""
    listing = db.get(models.Listing, listing_id)
    if listing is None or listing.user_id != user.id:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            tr("Анкета не найдена", "Хабарландыру табылмады", "Listing not found"),
        )
    return listing


@app.patch(
    "/listings/{listing_id}",
    response_model=schemas.ListingOut,
    tags=["Поиск людей"],
    summary="Изменить свою анкету",
    description=(
        "Передаются только поля, которые нужно поменять. У анкеты «ищу группу» можно поменять "
        "сервис и текст, у анкеты группы — только текст: сервис, доля и места берутся из группы."
    ),
)
def update_listing(
    listing_id: int,
    data: schemas.ListingUpdate,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    listing = my_listing(db, listing_id, user)
    if data.service_name is not None:
        if listing.kind == models.LISTING_OFFER:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                tr(
                    "Сервис анкеты группы меняется вместе с группой",
                    "Топ хабарландыруының сервисі топпен бірге өзгереді",
                    "A group listing's service changes with the group",
                ),
            )
        listing.service_name = data.service_name
    if data.text is not None:
        listing.text = data.text
    db.commit()
    db.refresh(listing)
    return listing_to_schema(listing, user, average_ratings(db, [user.id]))


@app.delete(
    "/listings/{listing_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Поиск людей"],
    summary="Удалить свою анкету",
)
def delete_listing(
    listing_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.delete(my_listing(db, listing_id, user))
    db.commit()


@app.post(
    "/users/{user_id}/block",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Поиск людей"],
    summary="Заблокировать человека",
    description=(
        "Вы больше не сможете писать друг другу и не увидите анкет друг друга. "
        "Разблокировать — тот же адрес с методом DELETE."
    ),
)
def block_user(
    user_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user_id == user.id:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            tr("Себя заблокировать нельзя", "Өзіңізді бұғаттауға болмайды", "You can't block yourself"),
        )
    if db.get(models.User, user_id) is None:
        raise person_not_found()
    already = db.scalar(
        select(models.Block.id)
        .where(models.Block.user_id == user.id)
        .where(models.Block.blocked_user_id == user_id)
    )
    if already is None:
        db.add(models.Block(user_id=user.id, blocked_user_id=user_id))
        db.commit()


@app.delete(
    "/users/{user_id}/block",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Поиск людей"],
    summary="Разблокировать человека",
)
def unblock_user(
    user_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.execute(
        delete(models.Block)
        .where(models.Block.user_id == user.id)
        .where(models.Block.blocked_user_id == user_id)
    )
    db.commit()


@app.post(
    "/reports",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Поиск людей"],
    summary="Пожаловаться на человека или его анкету",
    description=(
        "Команде SubShare придёт сообщение. С жалобой команда увидит текст анкеты (listing_id) "
        "или последние сообщения этого человека вам. Повторная жалоба на то же самое, "
        "пока команда не разобралась, ничего не меняет."
    ),
)
def create_report(
    data: schemas.ReportIn,
    tasks: BackgroundTasks,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    other = chat_partner(db, user, data.user_id)  # жаловаться можно на автора анкеты или собеседника
    if data.listing_id is not None:
        listing = db.get(models.Listing, data.listing_id)
        if listing is None or listing.user_id != other.id:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                tr("Анкета не найдена", "Хабарландыру табылмады", "Listing not found"),
            )
        details = f"Анкета «{listing.service_name}»: {listing.text or '(без текста)'}"
    else:
        last = db.scalars(
            select(models.DirectMessage)
            .where(models.DirectMessage.from_user_id == other.id)
            .where(models.DirectMessage.to_user_id == user.id)
            .order_by(models.DirectMessage.id.desc())
            .limit(10)
        ).all()
        details = "\n".join(m.text or "(приглашение в группу)" for m in reversed(last))
    already = db.scalar(
        select(models.Report.id)
        .where(models.Report.from_user_id == user.id)
        .where(models.Report.user_id == other.id)
        .where(models.Report.listing_id == data.listing_id)
        .where(models.Report.resolved.is_(False))
    )
    if already is not None:
        return
    db.add(
        models.Report(
            from_user_id=user.id,
            user_id=other.id,
            listing_id=data.listing_id,
            reason=data.reason,
            details=details[:2000],
        )
    )
    db.commit()
    for person in team(db):
        text = tr(
            "SubShare: жалоба на {name} ({phone}) — {reason}. Разберитесь на странице {url}",
            "SubShare: {name} ({phone}) туралы шағым — {reason}. Мына бетте қараңыз: {url}",
            "SubShare: a report about {name} ({phone}) — {reason}. Check it on {url}",
            lang=person.language,
        ).format(
            name=other.name,
            phone=other.phone or "—",
            reason=tr(*REPORT_REASONS[data.reason], lang=person.language),
            url=f"{APP_URL}/admin.html",
        )
        send_to(tasks, person, text)  # команде — только в Telegram


# ---------- Личные чаты ----------


@app.get(
    "/chats",
    response_model=list[schemas.ChatPreviewOut],
    tags=["Личные чаты"],
    summary="Мои личные чаты",
    description="С кем я переписываюсь: последнее сообщение и сколько новых. Сначала — свежие.",
)
def list_chats(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    messages = db.scalars(
        select(models.DirectMessage)
        .where(
            or_(models.DirectMessage.from_user_id == user.id, models.DirectMessage.to_user_id == user.id)
        )
        .order_by(models.DirectMessage.id.desc())
    ).all()
    last = {}  # собеседник → последнее сообщение (сообщения идут от новых к старым)
    unread = {}  # собеседник → сколько его сообщений ещё не прочитано
    for message in messages:
        other = message.to_user_id if message.from_user_id == user.id else message.from_user_id
        last.setdefault(other, message)
        if message.to_user_id == user.id and not message.is_read:
            unread[other] = unread.get(other, 0) + 1
    people = {
        person.id: person
        for person in db.scalars(select(models.User).where(models.User.id.in_(list(last)))).all()
    }
    i_blocked = set(
        db.scalars(select(models.Block.blocked_user_id).where(models.Block.user_id == user.id)).all()
    )
    return [
        schemas.ChatPreviewOut(
            user_id=other,
            user_name=people[other].name,
            last_text=message.text,
            last_is_invite=message.invite_group_id is not None,
            last_from_me=message.from_user_id == user.id,
            last_at=message.created_at.replace(microsecond=0, tzinfo=timezone.utc),
            unread=unread.get(other, 0),
            blocked_by_me=other in i_blocked,
        )
        for other, message in last.items()
    ]


# Этот адрес объявлен раньше /chats/{user_id}: иначе «unread» принялось бы за id человека
@app.get(
    "/chats/unread",
    response_model=schemas.UnreadOut,
    tags=["Личные чаты"],
    summary="Сколько новых личных сообщений",
    description="Для числа на вкладке «Чаты»: приложение спрашивает его время от времени.",
)
def chats_unread(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    count = db.scalar(
        select(func.count())
        .select_from(models.DirectMessage)
        .where(models.DirectMessage.to_user_id == user.id)
        .where(models.DirectMessage.is_read.is_(False))
    )
    return schemas.UnreadOut(count=count)


@app.get(
    "/chats/{user_id}",
    response_model=schemas.ChatOut,
    tags=["Личные чаты"],
    summary="Переписка с человеком",
    description=(
        f"Последние {CHAT_PAGE} сообщений — от старых к новым; более ранние — с параметром "
        "before, как в чате группы. Заодно отмечает сообщения прочитанными. Написать первым "
        "можно автору анкеты или по номеру телефона (POST /chats/by-phone), дальше — тому, "
        "с кем уже переписывались."
    ),
)
def get_chat(
    user_id: int,
    before: int | None = None,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    other = chat_partner(db, user, user_id)
    query = select(models.DirectMessage).where(between(user.id, other.id))
    if before is not None:
        query = query.where(models.DirectMessage.id < before)
    newest = db.scalars(query.order_by(models.DirectMessage.id.desc()).limit(CHAT_PAGE + 1)).all()
    messages = [direct_message_to_schema(db, m, user) for m in reversed(newest[:CHAT_PAGE])]
    rating, count = average_ratings(db, [other.id]).get(other.id, (None, 0))
    blockers = block_owners(db, user, other)
    pinned = db.scalar(
        select(models.DirectMessage)
        .where(between(user.id, other.id))
        .where(models.DirectMessage.pinned_at.is_not(None))
        .order_by(models.DirectMessage.pinned_at.desc())
        .limit(1)
    )
    result = schemas.ChatOut(
        user=schemas.ChatUserOut(id=other.id, name=other.name, rating=rating, ratings_count=count),
        messages=messages,
        has_more=len(newest) > CHAT_PAGE,
        blocked_by_me=user.id in blockers,
        can_write=not blockers,
        pinned=direct_message_to_schema(db, pinned, user) if pinned else None,
    )
    if before is None and newest:
        # Человек открыл переписку: всё, что ему написали до последнего сообщения на экране, прочитано
        db.execute(
            update(models.DirectMessage)
            .where(models.DirectMessage.from_user_id == other.id)
            .where(models.DirectMessage.to_user_id == user.id)
            .where(models.DirectMessage.id <= newest[0].id)
            .where(models.DirectMessage.is_read.is_(False))
            .values(is_read=True)
        )
        db.commit()
    return result


@app.post(
    "/chats/{user_id}/messages",
    response_model=schemas.DirectMessageOut,
    status_code=status.HTTP_201_CREATED,
    tags=["Личные чаты"],
    summary="Написать человеку",
    description=(
        "Сообщение — до 1000 символов. О первом непрочитанном сообщении бот напишет получателю "
        "в Telegram; пока тот не откроет переписку, бот больше не пишет. reply_to_id — ответ "
        "на сообщение из этой переписки."
    ),
)
def send_direct_message(
    user_id: int,
    data: schemas.MessageIn,
    tasks: BackgroundTasks,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    other = chat_partner(db, user, user_id)
    check_can_write(db, user, other)
    if data.reply_to_id is not None:
        original = db.get(models.DirectMessage, data.reply_to_id)
        if original is None or {original.from_user_id, original.to_user_id} != {user.id, other.id}:
            raise reply_not_found()
    message = models.DirectMessage(
        from_user_id=user.id, to_user_id=other.id, text=data.text, reply_to_id=data.reply_to_id
    )
    db.add(message)
    db.flush()  # чтобы у сообщения появились id и время
    result = direct_message_to_schema(db, message, user)
    notify_direct(tasks, db, message, user, other)
    db.commit()
    return result


@app.post(
    "/chats/by-phone",
    response_model=schemas.ChatUserOut,
    status_code=status.HTTP_201_CREATED,
    tags=["Личные чаты"],
    summary="Написать человеку по номеру телефона",
    description=(
        "Первое сообщение тому, чей номер вы знаете, — так переписку можно начать и без анкеты. "
        "В ответе — собеседник; дальше переписка идёт как обычно (GET /chats/{user_id}). "
        "Человека с таким номером нет в SubShare — 404."
    ),
)
def send_direct_by_phone(
    data: schemas.ChatByPhoneIn,
    tasks: BackgroundTasks,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    other = db.scalar(select(models.User).where(models.User.phone == data.phone))
    if other is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            tr(
                "Человека с таким номером нет в SubShare",
                "SubShare-де мұндай нөмірі бар адам жоқ",
                "There's no one with this number on SubShare",
            ),
        )
    if other.id == user.id:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            tr("Это ваш номер", "Бұл — сіздің нөміріңіз", "That's your own number"),
        )
    check_can_write(db, user, other)
    message = models.DirectMessage(from_user_id=user.id, to_user_id=other.id, text=data.text)
    db.add(message)
    db.flush()  # чтобы у сообщения появился id: по нему бот решает, писать ли получателю
    notify_direct(tasks, db, message, user, other)
    db.commit()
    rating, count = average_ratings(db, [other.id]).get(other.id, (None, 0))
    return schemas.ChatUserOut(id=other.id, name=other.name, rating=rating, ratings_count=count)


@app.post(
    "/chats/{user_id}/invite",
    response_model=schemas.DirectMessageOut,
    status_code=status.HTTP_201_CREATED,
    tags=["Личные чаты"],
    summary="Пригласить человека в свою группу",
    description=(
        "В переписке появится приглашение: человек увидит группу и свою долю и вступит сам. "
        "Пригласить может только владелец группы, и в группе должно быть свободное место."
    ),
)
def invite_from_chat(
    user_id: int,
    data: schemas.ChatInviteIn,
    tasks: BackgroundTasks,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    other = chat_partner(db, user, user_id)
    check_can_write(db, user, other)
    group = get_my_group(db, data.group_id, user)
    check_owner(group, user)
    if find_membership(group, other.id):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            tr(
                f"{other.name} уже в этой группе",
                f"{other.name} осы топта бар",
                f"{other.name} is already in this group",
            ),
        )
    if is_full(group):
        raise no_free_places()
    message = models.DirectMessage(from_user_id=user.id, to_user_id=other.id, invite_group_id=group.id)
    db.add(message)
    db.flush()
    result = direct_message_to_schema(db, message, user)
    notify_direct(tasks, db, message, user, other, group)
    db.commit()
    return result


@app.post(
    "/chats/messages/{message_id}/join",
    response_model=schemas.GroupOut,
    tags=["Личные чаты"],
    summary="Вступить в группу по приглашению из личного чата",
    description="Если вы уже в группе — просто вернёт её. Владелец получит сообщение в Telegram.",
)
def join_from_chat(
    message_id: int,
    tasks: BackgroundTasks,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    message = db.get(models.DirectMessage, message_id)
    if message is None or message.to_user_id != user.id or message.invite_group_id is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            tr("Приглашение не найдено", "Шақыру табылмады", "Invite not found"),
        )
    group = db.get(models.SubscriptionGroup, message.invite_group_id)
    # Группу удалили или с владельцем теперь блокировка — приглашение не действует
    if group is None or group.owner_id != message.from_user_id or block_owners(db, user, group.owner):
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            tr(
                "Приглашение больше не действует",
                "Шақыру енді жарамсыз",
                "This invite no longer works",
            ),
        )
    if find_membership(group, user.id) is None:
        add_member_to_group(db, group, user.id)  # мест нет — ошибка 400
        db.commit()
        db.refresh(group)
        owner = group.owner
        text = tr(
            "SubShare: в группе «{group}» новый участник — {name} (по вашему приглашению в личном чате).",
            "SubShare: «{group}» тобында жаңа қатысушы — {name} (жеке чаттағы шақыруыңыз бойынша).",
            "SubShare: {name} joined your group “{group}” from your invite in a private chat.",
            lang=owner.language,
        ).format(group=group.name, name=user.name)
        send_to(tasks, owner, text)
    return group_to_schema(db, group, user)


def find_direct_message(db: Session, message_id: int, user: models.User) -> models.DirectMessage:
    """Сообщение из своей переписки (своё или собеседника). Чужую переписку не показываем — 404."""
    message = db.get(models.DirectMessage, message_id)
    if message is None or user.id not in (message.from_user_id, message.to_user_id):
        raise message_not_found()
    return message


def my_direct_message(db: Session, message_id: int, user: models.User) -> models.DirectMessage:
    """Своё личное сообщение — чтобы изменить или удалить его. Сообщение собеседника — 403."""
    message = find_direct_message(db, message_id, user)
    if message.from_user_id != user.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            tr(
                "Изменить или удалить можно только своё сообщение",
                "Тек өз хабарламаңызды өзгертуге немесе өшіруге болады",
                "You can only edit or delete your own messages",
            ),
        )
    return message


@app.patch(
    "/chats/messages/{message_id}",
    response_model=schemas.DirectMessageOut,
    tags=["Личные чаты"],
    summary="Изменить своё личное сообщение",
    description=(
        "Только автор. У сообщения появится пометка «изменено». Приглашение в группу изменить "
        "нельзя — его можно удалить и отправить новое. Если кто-то из двоих заблокировал "
        "другого, менять сообщения нельзя."
    ),
)
def edit_direct_message(
    message_id: int,
    data: schemas.MessageEdit,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    message = my_direct_message(db, message_id, user)
    if message.invite_group_id is not None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            tr(
                "Приглашение нельзя изменить — удалите его и отправьте новое",
                "Шақыруды өзгерту мүмкін емес — оны өшіріп, жаңасын жіберіңіз",
                "An invitation can't be edited — delete it and send a new one",
            ),
        )
    # Изменить — почти то же, что написать заново: при блокировке нельзя
    check_can_write(db, user, db.get(models.User, message.to_user_id))
    change_text(message, data.text)
    db.commit()
    return direct_message_to_schema(db, message, user)


@app.delete(
    "/chats/messages/{message_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Личные чаты"],
    summary="Удалить своё личное сообщение",
    description=(
        "Только автор; сообщение пропадёт у обоих. Удалённое приглашение в группу перестаёт "
        "действовать. Удалить можно и при блокировке."
    ),
)
def delete_direct_message(
    message_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.delete(my_direct_message(db, message_id, user))
    db.commit()


@app.post(
    "/chats/messages/{message_id}/pin",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Личные чаты"],
    summary="Закрепить сообщение в личном чате",
    description=(
        "Закрепить может любой из двоих — закреплённое оба видят вверху переписки (pinned в ответе "
        "GET /chats/{user_id}). Закреплено может быть одно: прежнее открепляется. При блокировке "
        "закреплять нельзя."
    ),
)
def pin_direct_message(
    message_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    message = find_direct_message(db, message_id, user)
    other_id = message.to_user_id if message.from_user_id == user.id else message.from_user_id
    check_can_write(db, user, db.get(models.User, other_id))
    db.execute(
        update(models.DirectMessage)
        .where(between(user.id, other_id))
        .where(models.DirectMessage.pinned_at.is_not(None))
        .values(pinned_at=None)
    )
    message.pinned_at = utcnow()
    db.commit()


@app.delete(
    "/chats/messages/{message_id}/pin",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Личные чаты"],
    summary="Открепить сообщение в личном чате",
    description="Открепить может любой из двоих — и при блокировке тоже.",
)
def unpin_direct_message(
    message_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    find_direct_message(db, message_id, user).pinned_at = None
    db.commit()


# ---------- Команда SubShare ----------


@app.get(
    "/admin/stats",
    response_model=schemas.StatsOut,
    tags=["Команда"],
    summary="Статистика: аккаунты и группы",
    description=(
        "Для команды SubShare: сколько аккаунтов и групп, список аккаунтов. Доступно только "
        "номерам из переменной окружения ADMIN_PHONES, остальным — 403."
    ),
)
def admin_stats(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    check_admin(user)
    users = db.scalars(select(models.User).order_by(models.User.id.desc())).all()
    # Аккаунт — тот, кто сам входил (через Telegram; на компьютере — демо по паролю).
    # Остальных пока только добавили в группу по номеру
    accounts = [u for u in users if u.telegram_id is not None or u.password_hash is not None]
    # В скольких группах каждый — одним запросом, а не отдельным на каждого человека
    group_counts = dict(
        db.execute(
            select(models.Membership.user_id, func.count()).group_by(models.Membership.user_id)
        ).all()
    )
    return schemas.StatsOut(
        accounts=len(accounts),
        invited=len(users) - len(accounts),
        groups=db.scalar(select(func.count()).select_from(models.SubscriptionGroup)),
        clients=[
            schemas.ClientOut(
                name=u.name,
                phone=u.phone,
                email=u.email,
                language=u.language,
                groups=group_counts.get(u.id, 0),
            )
            for u in accounts
        ],
    )


def get_app_payment(db: Session, payment_id: int) -> models.AppPayment:
    payment = db.get(models.AppPayment, payment_id)
    if payment is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            tr(f"Оплата {payment_id} не найдена", f"{payment_id} төлемі табылмады", f"Payment {payment_id} not found"),
        )
    return payment


@app.get(
    "/admin/app-payments",
    response_model=schemas.AppPaymentsOut,
    tags=["Команда"],
    summary="Оплаты приложения: какие переводы проверить",
    description="Для команды SubShare (номера из ADMIN_PHONES): все оплаты приложения, новые сверху.",
)
def admin_app_payments(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    check_admin(user)
    payments = db.scalars(
        select(models.AppPayment)
        .options(selectinload(models.AppPayment.user))
        .order_by(models.AppPayment.id.desc())
    ).all()
    paid = [p for p in payments if p.status == models.APP_PAYMENT_PAID]
    return schemas.AppPaymentsOut(
        paid_count=len(paid),
        paid_total=sum(p.amount for p in paid),
        payers=len({p.user_id for p in paid}),
        waiting=sum(p.status == models.APP_PAYMENT_SENT for p in payments),
        payments=[app_payment_to_schema(p) for p in payments],
    )


@app.post(
    "/admin/app-payments/{payment_id}/confirm",
    response_model=schemas.AppPaymentOut,
    tags=["Команда"],
    summary="Перевод за приложение пришёл (команда)",
    description="Человек получит сообщение «Оплата получена». Подтвердить можно и перевод, который сначала не нашли.",
)
def admin_confirm_app_payment(
    payment_id: int,
    tasks: BackgroundTasks,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    check_admin(user)
    payment = get_app_payment(db, payment_id)
    if payment.status == models.APP_PAYMENT_PAID:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            tr("Эта оплата уже подтверждена", "Бұл төлем расталған", "This payment is already confirmed"),
        )
    payment.status = models.APP_PAYMENT_PAID
    payment.checked_at = utcnow()
    db.commit()
    app_message(tasks, "confirmed", payment.user, date=payment.paid_until.strftime("%d.%m.%Y"))
    return app_payment_to_schema(payment)


@app.post(
    "/admin/app-payments/{payment_id}/reject",
    response_model=schemas.AppPaymentOut,
    tags=["Команда"],
    summary="Перевод за приложение не пришёл (команда)",
    description="Оплаченные дни не засчитываются; человек получит сообщение и сможет отметить перевод снова.",
)
def admin_reject_app_payment(
    payment_id: int,
    tasks: BackgroundTasks,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    check_admin(user)
    payment = get_app_payment(db, payment_id)
    if payment.status != models.APP_PAYMENT_SENT:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            tr(
                "Эту оплату уже проверили",
                "Бұл төлем тексерілген",
                "This payment has already been checked",
            ),
        )
    payment.status = models.APP_PAYMENT_REJECTED
    payment.checked_at = utcnow()
    db.commit()
    app_message(tasks, "rejected", payment.user, amount=format_tenge(payment.amount))
    return app_payment_to_schema(payment)


@app.get(
    "/admin/reports",
    response_model=list[schemas.ReportOut],
    tags=["Команда"],
    summary="Жалобы на людей и анкеты",
    description="Сначала новые (до 200). Только для номеров из ADMIN_PHONES.",
)
def admin_reports(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    check_admin(user)
    reports = db.scalars(
        select(models.Report)
        .options(selectinload(models.Report.from_user), selectinload(models.Report.user))
        .order_by(models.Report.id.desc())
        .limit(200)
    ).all()
    return [report_to_schema(db, report) for report in reports]


@app.post(
    "/admin/reports/{report_id}/resolve",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Команда"],
    summary="Жалоба разобрана",
)
def admin_resolve_report(
    report_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    check_admin(user)
    report = db.get(models.Report, report_id)
    if report is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, tr("Жалоба не найдена", "Шағым табылмады", "Report not found")
        )
    report.resolved = True
    db.commit()


@app.delete(
    "/admin/listings/{listing_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Команда"],
    summary="Удалить чужую анкету (по жалобе)",
    description="Жалобы на эту анкету отмечаются разобранными.",
)
def admin_delete_listing(
    listing_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    check_admin(user)
    listing = db.get(models.Listing, listing_id)
    if listing is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            tr("Анкета не найдена", "Хабарландыру табылмады", "Listing not found"),
        )
    db.delete(listing)
    db.execute(
        update(models.Report).where(models.Report.listing_id == listing_id).values(resolved=True)
    )
    db.commit()


# ---------- Оплата приложения для Android ----------


@app.get(
    "/pricing",
    response_model=schemas.PricingOut,
    tags=["Оплата приложения"],
    summary="Цена приложения для Android",
    description="Работает без входа: сайт показывает цену рядом с кнопкой «Скачать».",
)
def get_pricing():
    return schemas.PricingOut(enabled=bool(KASPI_PHONE), price=APP_PRICE)


@app.get(
    "/me/app-access",
    response_model=schemas.AppAccessOut,
    tags=["Оплата приложения"],
    summary="Оплачено ли у меня приложение для Android",
)
def get_app_access(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    return app_access(db, user)


@app.post(
    "/me/app-access/sent",
    response_model=schemas.AppAccessOut,
    tags=["Оплата приложения"],
    summary="Я перевёл деньги за приложение",
    description=(
        "Человек перевёл цену месяца на Kaspi по номеру из GET /me/app-access и отмечает это здесь. "
        "Скачать APK можно, когда команда проверит перевод и подтвердит его на admin.html. "
        "Каждая оплата — ещё 30 дней: продление начинается с конца прошлой оплаты."
    ),
)
def mark_app_payment_sent(
    tasks: BackgroundTasks,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    access = app_access(db, user)
    if not access.enabled:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            tr(
                "Платить не нужно — приложение сейчас бесплатное",
                "Төлеудің қажеті жоқ — қосымша қазір тегін",
                "No payment needed — the app is free right now",
            ),
        )
    if access.waiting:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            tr(
                "Мы ещё проверяем ваш прошлый перевод — подождите, пожалуйста",
                "Алдыңғы аударымыңызды әлі тексеріп жатырмыз — күте тұрыңыз",
                "We're still checking your previous transfer — please wait",
            ),
        )
    # Оплачено ещё на несколько дней — новый месяц начнётся, когда они закончатся
    start = max(today_kz(), access.paid_until or today_kz())
    payment = models.AppPayment(
        user_id=user.id, amount=APP_PRICE, paid_until=start + timedelta(days=APP_PAID_DAYS)
    )
    db.add(payment)
    db.commit()
    db.refresh(payment)
    notify_team(tasks, db, payment)
    return app_access(db, user)


# ---------- Отзывы ----------

FEEDBACK_LIMIT = 5  # сколько отзывов в час можно оставить с одного аккаунта или адреса
# Когда оставляли отзывы: ключ — аккаунт или IP-адрес. Счётчик живёт в памяти сервера
# и обнуляется при перезапуске — для защиты от спама этого хватает
feedback_times: dict[str, list[datetime]] = {}

FEEDBACK_MESSAGE = (
    "SubShare: новый отзыв {stars} от {name}:\n{text}\n\nВсе отзывы: {url}",
    "SubShare: жаңа пікір {stars}, авторы — {name}:\n{text}\n\nБарлық пікірлер: {url}",
    "SubShare: new feedback {stars} from {name}:\n{text}\n\nAll feedback: {url}",
)


def client_ip(request: Request) -> str:
    """IP-адрес того, кто прислал запрос. На Render запрос приходит через прокси,
    и настоящий адрес — первый в заголовке X-Forwarded-For."""
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return forwarded or (request.client.host if request.client else "")


def too_many_feedbacks(key: str) -> bool:
    """True — за последний час с этого аккаунта или адреса уже было FEEDBACK_LIMIT отзывов."""
    hour_ago = utcnow() - timedelta(hours=1)
    recent = [moment for moment in feedback_times.get(key, []) if moment > hour_ago]
    if len(recent) >= FEEDBACK_LIMIT:
        feedback_times[key] = recent
        return True
    feedback_times[key] = recent + [utcnow()]
    return False


@app.post(
    "/feedback",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Отзывы"],
    summary="Оставить отзыв о SubShare",
    description=(
        "Работает и без входа (форма на сайте). С ключом входа отзыв подписан именем автора. "
        "Команде (ADMIN_PHONES) о новом отзыве пишет бот. "
        "Не больше 5 отзывов в час с одного аккаунта или адреса (иначе 429)."
    ),
)
def send_feedback(
    data: schemas.FeedbackIn,
    request: Request,
    tasks: BackgroundTasks,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
):
    # Вход не обязателен: есть действующий ключ — отзыв от этого человека, нет — от гостя
    token = (
        db.scalar(select(models.Token).where(models.Token.token_hash == hash_token(credentials.credentials)))
        if credentials
        else None
    )
    user = token.user if token else None
    if too_many_feedbacks(f"user:{user.id}" if user else f"ip:{client_ip(request)}"):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            tr(
                "Слишком много отзывов подряд — попробуйте через час",
                "Пікір тым көп болды — бір сағаттан кейін қайталап көріңіз",
                "Too many reviews in a row — please try again in an hour",
            ),
        )
    feedback = models.Feedback(
        user_id=user.id if user else None,
        stars=data.stars,
        text=data.text.strip(),
        contact=data.contact.strip(),
        source=data.source,
    )
    db.add(feedback)
    db.commit()
    for person in team(db):
        guest = tr("гость сайта", "сайт қонағы", "a website visitor", lang=person.language)
        name = user.name if user else guest + (f" ({feedback.contact})" if feedback.contact else "")
        text = tr(*FEEDBACK_MESSAGE, lang=person.language).format(
            stars="★" * feedback.stars + "☆" * (5 - feedback.stars),
            name=name,
            text=feedback.text or "—",
            url=f"{APP_URL}/admin.html",
        )
        send_to(tasks, person, text)  # без темы: команде — только в Telegram


@app.get(
    "/admin/feedback",
    response_model=schemas.FeedbackListOut,
    tags=["Команда"],
    summary="Отзывы о SubShare",
    description="Сколько отзывов, средняя оценка и последние 200, новые сверху. Только для номеров из ADMIN_PHONES.",
)
def admin_feedback(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    check_admin(user)
    count, average = db.execute(select(func.count(), func.avg(models.Feedback.stars))).one()
    items = db.scalars(
        select(models.Feedback)
        .options(selectinload(models.Feedback.user))
        .order_by(models.Feedback.id.desc())
        .limit(200)
    ).all()
    return schemas.FeedbackListOut(
        count=count,
        average=round(float(average), 1) if average is not None else None,
        items=[
            schemas.FeedbackOut(
                id=f.id,
                stars=f.stars,
                text=f.text,
                contact=f.contact,
                source=f.source,
                user_name=f.user.name if f.user else None,
                user_phone=f.user.phone if f.user else None,
                # Время UTC — с поясом: страница покажет его по часам компьютера
                created_at=f.created_at.replace(microsecond=0, tzinfo=timezone.utc),
            )
            for f in items
        ],
    )
