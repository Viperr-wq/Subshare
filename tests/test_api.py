"""
Автоматические тесты. Запуск: pytest

Каждый тест работает с отдельной временной базой в памяти,
поэтому настоящий файл subshare.db не затрагивается.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import re
from datetime import date, timedelta

from app import mail, models, telegram
from app.database import Base, get_db
from app.logic import check_password, hash_password, normalize_phone, split_price, utcnow
from app.main import app

PASSWORD = "secret-123"  # пароль демо-пользователей в тестах


@pytest.fixture
def new_session():
    """Временная база в памяти. new_session() открывает сеанс работы с ней."""
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    # Как в app/database.py: SQLite сам не проверяет связи между таблицами — включаем,
    # чтобы тесты ловили, например, удаление записи, на которую ещё ссылаются другие
    event.listen(test_engine, "connect", lambda connection, _: connection.execute("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(bind=test_engine)
    return sessionmaker(bind=test_engine, autoflush=False)


@pytest.fixture
def client(new_session):
    def override_get_db():
        db = new_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def bot(monkeypatch):
    """
    Ненастоящий Telegram: ключ бота «есть», а сообщения не уходят в интернет,
    а складываются в список bot — тест может проверить, что написал бот.
    """
    sent = []
    monkeypatch.setattr(telegram, "BOT_TOKEN", "test-token")
    monkeypatch.setattr(telegram, "bot_username", "SubShareTestBot")
    monkeypatch.setattr(telegram, "call", lambda method, **params: sent.append(params))
    return sent


@pytest.fixture(autouse=True)
def mails(monkeypatch):
    """Ненастоящая почта: письма не уходят в интернет, а складываются в список mails."""
    sent = []

    def send(to, subject, text):
        sent.append({"to": to, "subject": subject, "text": text})
        return True

    monkeypatch.setattr(mail, "send", send)
    return sent


EMAIL = "aruzhan@example.com"


def code_from(mails):
    """Код из последнего письма — 6 цифр."""
    return re.search(r"\d{6}", mails[-1]["text"]).group()


def other_code(code):
    """Заведомо неверный код."""
    return "111111" if code != "111111" else "222222"


def register_by_email(client, mails, email=EMAIL, phone="+77010000001", name="Аружан"):
    """Регистрация по почте, как в приложении: данные → код из письма → аккаунт."""
    data = {"name": name, "email": email, "phone": phone, "password": PASSWORD}
    assert client.post("/register/email", json=data).status_code == 200
    response = client.post("/register/email/confirm", json={"email": email, "code": code_from(mails)})
    assert response.status_code == 201
    return response.json()


def texts_to(bot, telegram_id):
    """Что бот написал человеку с этим id в Telegram."""
    return [m["text"] for m in bot if m.get("chat_id") == telegram_id]


def tg_id(phone):
    """id в Telegram для тестового пользователя — просто цифры его номера."""
    return int(phone[2:])


def tg(client, telegram_id, **message):
    """Сообщение боту от человека — так его присылает Telegram."""
    update = {"update_id": 1, "message": {"from": {"id": telegram_id, "language_code": "ru"}, **message}}
    headers = {"X-Telegram-Bot-Api-Secret-Token": telegram.webhook_secret()}
    return client.post("/telegram/webhook", json=update, headers=headers)


def share_contact(client, telegram_id, phone, name):
    contact = {"phone_number": phone.lstrip("+"), "first_name": name, "user_id": telegram_id}
    return tg(client, telegram_id, contact=contact)


def pin_from(answer):
    """Код из 6 цифр, который бот прислал в ответ на номер."""
    return re.search(r"<code>(\d{6})</code>", answer["text"]).group(1)


def make_user(client, name, phone):
    """
    Входит через Telegram, как в приложении: код → бот по ссылке → «Поделиться номером» →
    код из бота. auth — заголовок с ключом входа для запросов.
    """
    code = client.post("/login/telegram").json()["code"]
    tg(client, tg_id(phone), text=f"/start {code}")
    pin = pin_from(share_contact(client, tg_id(phone), phone, name).json())
    data = client.post("/login/telegram/check", json={"code": code, "pin": pin}).json()
    return {
        "id": data["user"]["id"],
        "phone": phone,
        "token": data["token"],
        "auth": {"Authorization": f"Bearer {data['token']}"},
    }


def make_demo_user(new_session, phone="+77010000001"):
    """Демо-пользователь с паролем, как в seed.py."""
    with new_session() as db:
        db.add(models.User(name="Демо", phone=phone, password_hash=hash_password(PASSWORD)))
        db.commit()


def login(client, phone, password=PASSWORD):
    return client.post("/login", json={"phone": phone, "password": password})


def count_users(new_session):
    with new_session() as db:
        return db.scalar(select(func.count()).select_from(models.User))


def make_netflix_group(client):
    """Пример из описания идеи: Netflix 6000 ₸ на 4 человека. Владелец — Аружан."""
    owner = make_user(client, "Аружан", "+77010000001")
    friends = [
        make_user(client, "Данияр", "+77010000002"),
        make_user(client, "Мадина", "+77010000003"),
        make_user(client, "Тимур", "+77010000004"),
    ]
    group = client.post(
        "/groups",
        json={
            "name": "Netflix с друзьями",
            "service_name": "Netflix",
            "total_price": 6000,
            "billing_day": 5,
            "max_members": 4,
        },
        headers=owner["auth"],
    ).json()
    for friend in friends:
        response = client.post(
            f"/groups/{group['id']}/invite",
            json={"name": "Друг", "phone": friend["phone"]},
            headers=owner["auth"],
        )
        assert response.status_code == 200
    return group["id"], owner, friends


def rate(client, group_id, person, target, stars):
    """person ставит участнику target оценку — от 1 до 5 звёзд."""
    return client.put(
        f"/groups/{group_id}/members/{target['id']}/rating",
        json={"stars": stars},
        headers=person["auth"],
    )


def member_in(group, person):
    """Участник person в ответе о группе."""
    return next(m for m in group["members"] if m["user_id"] == person["id"])


def chat_texts(client, group_id, person):
    """Тексты последних сообщений в чате группы — как их видит person."""
    page = client.get(f"/groups/{group_id}/messages", headers=person["auth"]).json()
    return [m["text"] for m in page["messages"]]


def count_rows(new_session, model):
    with new_session() as db:
        return db.scalar(select(func.count()).select_from(model))


# ---------- Логика: доли и пароли ----------


def test_split_even():
    assert split_price(6000, 4) == [1500, 1500, 1500, 1500]


def test_split_with_remainder_keeps_total():
    shares = split_price(5000, 3)
    assert shares == [1667, 1667, 1666]
    assert sum(shares) == 5000


def test_password_hash():
    stored = hash_password(PASSWORD)
    assert PASSWORD not in stored
    assert check_password(PASSWORD, stored)
    assert not check_password("secret-124", stored)
    # Соль у каждого хеша своя: одинаковые пароли дают разные хеши
    assert hash_password(PASSWORD) != stored


# ---------- Группы и платежи ----------


def test_server_is_alive(client):
    assert client.get("/").json()["status"] == "ok"


def test_group_shows_share_for_each_member(client):
    group_id, owner, _ = make_netflix_group(client)
    group = client.get(f"/groups/{group_id}", headers=owner["auth"]).json()

    assert group["members_count"] == 4
    assert [m["share"] for m in group["members"]] == [1500, 1500, 1500, 1500]
    assert group["members"][0]["user_id"] == owner["id"]
    assert group["members"][0]["is_owner"] is True


def test_monthly_payments_flow(client):
    group_id, owner, friends = make_netflix_group(client)
    daniyar, madina = friends[0], friends[1]
    url = f"/groups/{group_id}/payments/2026-10"

    # Выставляем счета за октябрь: 3 начисления по 1500 ₸ (владельцу — нет)
    status = client.post(url, headers=owner["auth"]).json()
    assert status["total_to_collect"] == 4500
    assert status["collected"] == 0
    assert len(status["payments"]) == 3
    assert all(p["amount"] == 1500 for p in status["payments"])
    assert owner["id"] not in [p["user_id"] for p in status["payments"]]
    assert status["payments"][0]["due_date"] == "2026-10-05"

    # Повторный вызов не создаёт дубликатов
    again = client.post(url, headers=owner["auth"]).json()
    assert len(again["payments"]) == 3

    # Данияр перевёл деньги и отметил это — пока это ещё не «оплачено»
    first_payment = status["payments"][0]
    assert first_payment["user_id"] == daniyar["id"]
    payment_url = f"/payments/{first_payment['id']}"
    sent = client.post(f"{payment_url}/sent", headers=daniyar["auth"]).json()
    assert sent["status"] == "sent"
    assert client.get(url, headers=owner["auth"]).json()["collected"] == 0
    assert len(client.get("/me/debts", headers=daniyar["auth"]).json()) == 1

    # Владелец подтвердил, что деньги пришли
    pay_url = f"{payment_url}/pay"
    paid = client.post(pay_url, headers=owner["auth"]).json()
    assert paid["status"] == "paid"
    assert paid["method"] == "manual"

    status = client.get(url, headers=owner["auth"]).json()
    assert status["collected"] == 1500
    assert status["outstanding"] == 3000

    # Повторно оплатить тот же платёж нельзя
    assert client.post(pay_url, headers=owner["auth"]).status_code == 409

    # У Данияра долгов нет, у Мадины — один
    assert client.get("/me/debts", headers=daniyar["auth"]).json() == []
    debts = client.get("/me/debts", headers=madina["auth"]).json()
    assert len(debts) == 1
    assert debts[0]["service_name"] == "Netflix"


def test_shares_recalculate_when_member_leaves(client):
    group_id, _, friends = make_netflix_group(client)
    timur = friends[2]

    response = client.delete(f"/groups/{group_id}/members/{timur['id']}", headers=timur["auth"])
    assert response.status_code == 200
    assert [m["share"] for m in response.json()["members"]] == [2000, 2000, 2000]


def test_owner_cannot_leave(client):
    group_id, owner, _ = make_netflix_group(client)
    response = client.delete(f"/groups/{group_id}/members/{owner['id']}", headers=owner["auth"])
    assert response.status_code == 400


def test_edit_group_recalculates_shares_but_keeps_old_invoices(client):
    group_id, owner, _ = make_netflix_group(client)
    auth = owner["auth"]

    # Выставляем счета за октябрь по старой цене: 6000 ₸ / 4 участника → по 1500 ₸
    before = client.post(f"/groups/{group_id}/payments/2026-10", headers=auth).json()
    assert all(p["amount"] == 1500 for p in before["payments"])

    # Поднимаем цену подписки 6000 → 8000 ₸
    response = client.patch(f"/groups/{group_id}", json={"total_price": 8000}, headers=auth)
    assert response.status_code == 200
    group = response.json()
    assert group["total_price"] == 8000
    # Доли пересчитались сами: 8000 ₸ / 4 → по 2000 ₸
    assert [m["share"] for m in group["members"]] == [2000, 2000, 2000, 2000]

    # А уже выставленные счета остались прежними (сумма зафиксирована при начислении)
    after = client.get(f"/groups/{group_id}/payments/2026-10", headers=auth).json()
    assert all(p["amount"] == 1500 for p in after["payments"])


def test_edit_group_partial_update(client):
    group_id, owner, _ = make_netflix_group(client)

    # Меняем только название и день оплаты — остальные поля не трогаем
    response = client.patch(
        f"/groups/{group_id}",
        json={"name": "Netflix с семьёй", "billing_day": 10},
        headers=owner["auth"],
    )
    assert response.status_code == 200
    group = response.json()
    assert group["name"] == "Netflix с семьёй"
    assert group["billing_day"] == 10
    # Непереданные поля остались прежними
    assert group["service_name"] == "Netflix"
    assert group["total_price"] == 6000
    assert group["max_members"] == 4


def test_edit_group_max_members_not_below_current(client):
    group_id, owner, _ = make_netflix_group(client)  # в группе уже 4 участника

    # Нельзя поставить лимит меньше текущего числа участников
    response = client.patch(f"/groups/{group_id}", json={"max_members": 3}, headers=owner["auth"])
    assert response.status_code == 400


def test_edit_group_bad_input_rejected(client):
    group_id, owner, _ = make_netflix_group(client)
    auth = owner["auth"]
    url = f"/groups/{group_id}"

    # Цена должна быть больше нуля
    assert client.patch(url, json={"total_price": 0}, headers=auth).status_code == 422
    # День оплаты только 1–28
    assert client.patch(url, json={"billing_day": 40}, headers=auth).status_code == 422
    # Несуществующая группа
    assert client.patch("/groups/999", json={"name": "X"}, headers=auth).status_code == 404


def test_group_is_full(client):
    group_id, owner, _ = make_netflix_group(client)
    make_user(client, "Ерлан", "+77010000005")
    response = client.post(
        f"/groups/{group_id}/invite",
        json={"name": "Ерлан", "phone": "+77010000005"},
        headers=owner["auth"],
    )
    assert response.status_code == 400


def test_bad_input_rejected(client):
    group_id, owner, _ = make_netflix_group(client)
    # Телефон не в формате +7XXXXXXXXXX, имя из одних пробелов
    invite_url = f"/groups/{group_id}/invite"
    bad_phone = {"name": "A", "phone": "12345"}
    assert client.post(invite_url, json=bad_phone, headers=owner["auth"]).status_code == 422
    blank_name = {"name": "   ", "phone": "+77010000009"}
    assert client.post(invite_url, json=blank_name, headers=owner["auth"]).status_code == 422
    # Неверный формат месяца
    response = client.get(f"/groups/{group_id}/payments/2026-13", headers=owner["auth"])
    assert response.status_code == 422
    # Несуществующая группа
    assert client.get("/groups/999", headers=owner["auth"]).status_code == 404


# ---------- Регистрация, вход и профиль ----------


def test_telegram_login_step_by_step(client, bot):
    start = client.post("/login/telegram").json()
    code = start["code"]
    assert start["url"] == f"https://t.me/SubShareTestBot?start={code}"
    # Человек ещё не поделился номером в боте — кода у него нет
    assert client.post("/login/telegram/check", json={"code": code, "pin": "123456"}).status_code == 400

    # Открыл бота по ссылке — бот просит поделиться номером
    answer = tg(client, 555, text=f"/start {code}").json()
    assert answer["reply_markup"]["keyboard"][0][0]["request_contact"] is True

    # Чужой контакт не подходит: номер должен быть свой
    stranger = {"phone_number": "77010000002", "first_name": "Кто-то", "user_id": 777}
    assert "свой номер" in tg(client, 555, contact=stranger).json()["text"]

    # Свой номер — бот присылает код из 6 цифр, а с ним приложение получает ключ
    check = {"code": code, "pin": pin_from(share_contact(client, 555, "+77010000001", "Аружан").json())}
    data = client.post("/login/telegram/check", json=check).json()
    assert data["user"] == {
        "id": 1, "name": "Аружан", "phone": "+77010000001", "email": None, "language": "ru"
    }
    me = client.get("/me", headers={"Authorization": f"Bearer {data['token']}"})
    assert me.json() == data["user"]

    # Код одноразовый
    assert client.post("/login/telegram/check", json=check).status_code == 410


def test_telegram_login_needs_code_from_bot(client):
    # Человека попросили открыть бота по чужой ссылке, и он поделился номером. Кто прислал
    # ссылку, без кода из бота в аккаунт не войдёт: подобрать 6 цифр дают только 5 попыток
    code = client.post("/login/telegram").json()["code"]
    tg(client, 555, text=f"/start {code}")
    pin = pin_from(share_contact(client, 555, "+77010000001", "Аружан").json())
    wrong = {"code": code, "pin": other_code(pin)}
    for _ in range(4):
        assert client.post("/login/telegram/check", json=wrong).status_code == 400
    assert client.post("/login/telegram/check", json=wrong).status_code == 410
    assert client.post("/login/telegram/check", json={"code": code, "pin": pin}).status_code == 410


def test_telegram_takes_number_from_email_account(client, mails):
    # По почте номер не проверяется: его мог вписать и чужой. Когда хозяин номера входит
    # через Telegram, аккаунт достаётся ему: вход по почте отключается, прежние входы завершаются
    stranger = register_by_email(client, mails, phone="+77010000001", name="Чужой")
    owner = make_user(client, "Аружан", "+77010000001")
    assert owner["id"] == stranger["user"]["id"]
    assert client.get("/me", headers={"Authorization": f"Bearer {stranger['token']}"}).status_code == 401
    assert client.post("/login/email", json={"email": EMAIL, "password": PASSWORD}).status_code == 401
    me = client.get("/me", headers=owner["auth"]).json()
    assert (me["name"], me["email"]) == ("Аружан", None)


def test_telegram_login_again_gives_same_account(client, new_session):
    first = make_user(client, "Аружан", "+77010000001")
    again = make_user(client, "Аружан", "+77010000001")
    assert again["id"] == first["id"]
    assert again["token"] != first["token"]  # каждый вход — новый ключ
    assert count_users(new_session) == 1


def test_telegram_login_code_expires(client, monkeypatch):
    code = client.post("/login/telegram").json()["code"]
    monkeypatch.setattr("app.main.utcnow", lambda: utcnow() + timedelta(minutes=11))
    assert client.post("/login/telegram/check", json={"code": code, "pin": "123456"}).status_code == 410
    assert "устарела" in tg(client, 555, text=f"/start {code}").json()["text"]


def test_bot_only_trusts_telegram(client):
    # Без секрета Telegram запрос к боту не принимаем — иначе любой мог бы «подтвердить» вход
    update = {"message": {"from": {"id": 1}, "text": "/start"}}
    response = client.post("/telegram/webhook", json=update)
    assert response.status_code == 403


def test_telegram_login_needs_bot(client, monkeypatch):
    monkeypatch.setattr(telegram, "BOT_TOKEN", "")
    assert client.post("/login/telegram").status_code == 503


def test_phone_from_telegram_normalized():
    assert normalize_phone("77011234567") == "+77011234567"
    assert normalize_phone("+7 701 123 45 67") == "+77011234567"
    assert normalize_phone("87011234567") == "+77011234567"
    assert normalize_phone("998901234567") is None  # не +7


def test_login_with_password(client, new_session):
    make_demo_user(new_session)

    response = login(client, "+77010000001")
    assert response.status_code == 200
    assert response.json()["user"]["name"] == "Демо"

    # Неверный пароль или незнакомый номер — 401, номер не в формате +7XXXXXXXXXX — 422
    assert login(client, "+77010000001", "wrong-password").status_code == 401
    assert login(client, "+77019999999").status_code == 401
    assert login(client, "8701").status_code == 422
    # У тех, кто входит через Telegram, пароля нет
    make_user(client, "Аружан", "+77010000002")
    assert login(client, "+77010000002").status_code == 401


def test_requests_without_token_rejected(client):
    group_id, _, _ = make_netflix_group(client)
    assert client.get("/me").status_code == 401
    assert client.get(f"/groups/{group_id}").status_code == 401
    fake = {"Authorization": "Bearer fake-token"}
    assert client.get("/me", headers=fake).status_code == 401


def test_logout_ends_only_this_login(client):
    site = make_user(client, "Аружан", "+77010000001")  # вход на сайте
    phone = make_user(client, "Аружан", "+77010000001")["auth"]  # и в приложении на телефоне

    assert client.post("/logout", headers=site["auth"]).status_code == 204
    assert client.get("/me", headers=site["auth"]).status_code == 401
    # На телефоне вход сохранился
    assert client.get("/me", headers=phone).status_code == 200


def test_password_and_token_not_stored_as_is(client, new_session):
    make_demo_user(new_session)
    token = login(client, "+77010000001").json()["token"]
    with new_session() as db:
        saved_user = db.scalar(select(models.User))
        saved_token = db.scalar(select(models.Token))
        assert PASSWORD not in saved_user.password_hash
        assert saved_token.token_hash != token


def test_user_groups_lists_only_own_groups(client):
    group_id, owner, friends = make_netflix_group(client)
    daniyar = friends[0]
    # Ещё одна группа: её создал Данияр, Аружан в ней нет
    other_id = client.post(
        "/groups",
        json={
            "name": "Музыка",
            "service_name": "Spotify",
            "total_price": 3000,
            "billing_day": 10,
            "max_members": 6,
        },
        headers=daniyar["auth"],
    ).json()["id"]

    owner_groups = client.get("/me/groups", headers=owner["auth"]).json()
    assert [g["id"] for g in owner_groups] == [group_id]
    daniyar_groups = client.get("/me/groups", headers=daniyar["auth"]).json()
    assert [g["id"] for g in daniyar_groups] == [group_id, other_id]


# ---------- Права доступа ----------


def test_stranger_cannot_see_group(client):
    group_id, _, _ = make_netflix_group(client)
    stranger = make_user(client, "Ерлан", "+77010000005")
    auth = stranger["auth"]
    # Чужую группу не видно — как будто её нет
    assert client.get(f"/groups/{group_id}", headers=auth).status_code == 404
    assert client.get(f"/groups/{group_id}/payments/2026-10", headers=auth).status_code == 404
    assert client.delete(f"/groups/{group_id}", headers=auth).status_code == 404


def test_only_owner_manages_group(client):
    group_id, owner, friends = make_netflix_group(client)
    member = friends[0]["auth"]
    url = f"/groups/{group_id}"
    madina_url = f"{url}/members/{friends[1]['id']}"
    erlan = {"name": "Ерлан", "phone": "+77010000005"}

    # Участник видит группу, но менять её не может
    assert client.get(url, headers=member).status_code == 200
    assert client.patch(url, json={"total_price": 1000}, headers=member).status_code == 403
    assert client.post(f"{url}/payments/2026-10", headers=member).status_code == 403
    assert client.post(f"{url}/invite", json=erlan, headers=member).status_code == 403
    assert client.delete(madina_url, headers=member).status_code == 403
    assert client.delete(url, headers=member).status_code == 403

    # А владелец может, например, убрать участника
    response = client.delete(madina_url, headers=owner["auth"])
    assert response.status_code == 200
    assert response.json()["members_count"] == 3


def test_who_can_mark_payment(client):
    group_id, owner, friends = make_netflix_group(client)
    daniyar, madina = friends[0]["auth"], friends[1]["auth"]
    payments = client.post(
        f"/groups/{group_id}/payments/2026-10", headers=owner["auth"]
    ).json()["payments"]
    url = f"/payments/{payments[0]['id']}"  # платёж Данияра

    # «Я перевёл» отмечает только сам плательщик
    assert client.post(f"{url}/sent", headers=madina).status_code == 403
    assert client.post(f"{url}/sent", headers=owner["auth"]).status_code == 403
    assert client.post(f"{url}/sent", headers=daniyar).status_code == 200
    assert client.post(f"{url}/sent", headers=daniyar).status_code == 409  # уже отмечено
    # «Деньги получены» подтверждает только владелец
    assert client.post(f"{url}/pay", headers=madina).status_code == 403
    assert client.post(f"{url}/pay", headers=daniyar).status_code == 403
    assert client.post(f"{url}/pay", headers=owner["auth"]).status_code == 200
    assert client.post(f"{url}/sent", headers=daniyar).status_code == 409  # уже оплачено


def test_owner_did_not_receive_money(client, bot):
    group_id, owner, friends = make_netflix_group(client)
    payment = client.post(
        f"/groups/{group_id}/payments/2026-10", headers=owner["auth"]
    ).json()["payments"][0]
    url = f"/payments/{payment['id']}"
    # Отменить можно только отмеченный перевод
    assert client.post(f"{url}/not-received", headers=owner["auth"]).status_code == 409

    client.post(f"{url}/sent", headers=friends[0]["auth"])
    # Владельцу пришло сообщение в Telegram
    assert any("Данияр" in t for t in texts_to(bot, tg_id(owner["phone"])))

    back = client.post(f"{url}/not-received", headers=owner["auth"]).json()
    assert back["status"] == "pending"
    assert any("не получил" in t for t in texts_to(bot, tg_id(friends[0]["phone"])))


# ---------- Приглашения ----------


def test_invite_by_phone(client):
    group_id, owner, friends = make_netflix_group(client)
    timur = friends[2]
    # Освобождаем место: Тимур выходит из группы
    left = client.delete(f"/groups/{group_id}/members/{timur['id']}", headers=timur["auth"])
    assert left.status_code == 200
    assert left.json()["members_count"] == 3

    # Нового человека добавляем по имени и номеру
    erlan = {"name": "Ерлан", "phone": "+77010000005"}
    response = client.post(f"/groups/{group_id}/invite", json=erlan, headers=owner["auth"])
    assert response.status_code == 200
    assert response.json()["members"][-1]["name"] == "Ерлан"

    # Повторно добавить того же человека нельзя
    again = client.post(f"/groups/{group_id}/invite", json=erlan, headers=owner["auth"])
    assert again.status_code == 409


def test_invited_friend_registers_and_gets_group(client):
    group_id, owner, friends = make_netflix_group(client)
    timur = friends[2]
    client.delete(f"/groups/{group_id}/members/{timur['id']}", headers=timur["auth"])
    client.post(
        f"/groups/{group_id}/invite",
        json={"name": "Ерлан", "phone": "+77010000005"},
        headers=owner["auth"],
    )

    # Ерлан входит через Telegram со своим номером
    erlan = make_user(client, "Ерлан Б.", "+77010000005")

    # Вход «забрал» аккаунт, созданный при приглашении, — вместе с группой и своим именем
    groups = client.get("/me/groups", headers=erlan["auth"]).json()
    assert [g["id"] for g in groups] == [group_id]
    assert groups[0]["members"][-1]["name"] == "Ерлан Б."


def test_invite_existing_user_keeps_registered_name(client, new_session):
    group_id, owner, friends = make_netflix_group(client)
    timur = friends[2]
    # Тимур вышел из группы
    left = client.delete(f"/groups/{group_id}/members/{timur['id']}", headers=timur["auth"])
    assert left.status_code == 200

    # Тимур уже зарегистрирован — находим его по номеру, нового пользователя не создаём
    group = client.post(
        f"/groups/{group_id}/invite",
        json={"name": "Тима", "phone": "+77010000004"},
        headers=owner["auth"],
    ).json()
    assert group["members"][-1]["user_id"] == timur["id"]
    assert group["members"][-1]["name"] == "Тимур"
    # Пользователей по-прежнему четверо
    assert count_users(new_session) == 4


def test_invite_to_full_group_does_not_create_user(client, new_session):
    group_id, owner, _ = make_netflix_group(client)  # уже 4 из 4
    response = client.post(
        f"/groups/{group_id}/invite",
        json={"name": "Ерлан", "phone": "+77010000005"},
        headers=owner["auth"],
    )
    assert response.status_code == 400
    # После ошибки Ерлан не должен остаться в базе
    assert count_users(new_session) == 4


# ---------- Разное ----------


def test_debt_shows_whom_to_pay(client):
    group_id, owner, friends = make_netflix_group(client)
    client.post(f"/groups/{group_id}/payments/2026-10", headers=owner["auth"])

    debt = client.get("/me/debts", headers=friends[1]["auth"]).json()[0]
    assert debt["owner_name"] == "Аружан"
    assert debt["owner_phone"] == "+77010000001"


def test_delete_group(client):
    group_id, owner, friends = make_netflix_group(client)
    auth = owner["auth"]
    client.post(f"/groups/{group_id}/payments/2026-10", headers=auth)

    assert client.delete(f"/groups/{group_id}", headers=auth).status_code == 204
    assert client.get(f"/groups/{group_id}", headers=auth).status_code == 404
    # Вместе с группой удалились и её счета
    assert client.get("/me/debts", headers=friends[1]["auth"]).json() == []
    assert client.delete(f"/groups/{group_id}", headers=auth).status_code == 404


def test_cors_allows_web_app(client):
    # Веб-версия приложения открыта на другом адресе — сервер должен разрешить ей запросы
    response = client.get("/", headers={"Origin": "https://subshare-app.onrender.com"})
    assert response.headers["access-control-allow-origin"] == "*"


def test_phone_only_with_usual_digits(client):
    # Номер из «полноширинных» цифр выглядит так же, но это другие символы — не принимаем
    group_id, owner, _ = make_netflix_group(client)
    odd_phone = "+7０７０１０００００１"
    invite = {"name": "А", "phone": odd_phone}
    response = client.post(f"/groups/{group_id}/invite", json=invite, headers=owner["auth"])
    assert response.status_code == 422
    assert login(client, odd_phone).status_code == 422


def test_too_big_price_rejected(client):
    group_id, owner, _ = make_netflix_group(client)
    auth = owner["auth"]
    # Лишние нули при вводе цены — понятная ошибка 422, а не сбой сервера
    too_big = {"total_price": 3_000_000_000}
    assert client.patch(f"/groups/{group_id}", json=too_big, headers=auth).status_code == 422
    new_group = {"name": "X", "service_name": "X", "billing_day": 1, "max_members": 2, **too_big}
    assert client.post("/groups", json=new_group, headers=auth).status_code == 422


def test_simultaneous_duplicate_gives_409(client, monkeypatch, new_session):
    owner = make_user(client, "Аружан", "+77010000001")
    make_user(client, "Данияр", "+77010000002")
    group = {"name": "X", "service_name": "X", "total_price": 1000, "billing_day": 1, "max_members": 4}
    group_id = client.post("/groups", json=group, headers=owner["auth"]).json()["id"]
    # Имитируем два одновременных запроса: проверка «такой номер уже есть?» не успела
    # увидеть Данияра, и дубликат остановила сама база данных.
    monkeypatch.setattr("app.main.find_user_by_phone", lambda db, phone: None)
    invite = {"name": "Данияр", "phone": "+77010000002"}
    response = client.post(f"/groups/{group_id}/invite", json=invite, headers=owner["auth"])
    assert response.status_code == 409
    # Дубликат в базу не попал
    assert count_users(new_session) == 2


def test_users_list_is_not_public(client):
    make_user(client, "Аружан", "+77010000001")
    # Списка всех пользователей с телефонами нет — его мог бы открыть кто угодно
    assert client.get("/users").status_code == 404


# ---------- Профиль, языки, удаление аккаунта ----------


def test_errors_in_three_languages(client):
    owner = make_user(client, "Аружан", "+77010000001")
    texts = {
        lang: client.get("/groups/999", headers={**owner["auth"], "Accept-Language": lang}).json()
        for lang in ("ru", "kk", "en-US,en;q=0.9")
    }
    assert texts["ru"]["detail"] == "Группа 999 не найдена"
    assert texts["kk"]["detail"] == "999 тобы табылмады"
    assert texts["en-US,en;q=0.9"]["detail"] == "Group 999 not found"


def test_change_name_and_language(client):
    user = make_user(client, "Аружан", "+77010000001")
    changed = client.patch("/me", json={"name": "Аружан К.", "language": "kk"}, headers=user["auth"])
    assert changed.json()["name"] == "Аружан К."
    assert changed.json()["language"] == "kk"
    assert client.patch("/me", json={"language": "de"}, headers=user["auth"]).status_code == 422
    assert client.patch("/me", json={"name": "  "}, headers=user["auth"]).status_code == 422


def test_delete_my_account(client, new_session):
    group_id, owner, friends = make_netflix_group(client)
    daniyar = friends[0]
    client.post(f"/groups/{group_id}/payments/2026-10", headers=owner["auth"])
    # Данияр пишет в чат и оценивает владельца, владелец — его
    client.post(f"/groups/{group_id}/messages", json={"text": "Всем пока!"}, headers=daniyar["auth"])
    rate(client, group_id, daniyar, owner, 4)
    rate(client, group_id, owner, daniyar, 5)

    # Участник удаляет аккаунт: он пропадает из группы вместе со своими счетами,
    # сообщениями и оценками — и теми, что поставил он, и теми, что поставили ему
    assert client.delete("/me", headers=daniyar["auth"]).status_code == 204
    assert client.get("/me", headers=daniyar["auth"]).status_code == 401
    group = client.get(f"/groups/{group_id}", headers=owner["auth"]).json()
    assert daniyar["id"] not in [m["user_id"] for m in group["members"]]
    payments = client.get(f"/groups/{group_id}/payments/2026-10", headers=owner["auth"]).json()
    assert len(payments["payments"]) == 2
    assert chat_texts(client, group_id, owner) == []
    assert member_in(group, owner)["ratings_count"] == 0
    assert count_rows(new_session, models.Rating) == 0

    # Владелец удаляет аккаунт — его группа удаляется целиком, вместе с чатом
    client.post(f"/groups/{group_id}/messages", json={"text": "Закрываю группу"}, headers=owner["auth"])
    assert client.delete("/me", headers=owner["auth"]).status_code == 204
    assert client.get("/me/groups", headers=friends[1]["auth"]).json() == []
    assert count_users(new_session) == 2
    assert count_rows(new_session, models.Message) == 0


# ---------- Ежедневные задачи: счета и напоминания ----------


def run_daily(client, monkeypatch, day, secret="cron-secret"):
    monkeypatch.setattr("app.main.CRON_SECRET", "cron-secret")
    monkeypatch.setattr("app.main.today_kz", lambda: day)
    return client.post("/tasks/daily", headers={"X-Cron-Secret": secret})


def test_daily_invoices_and_reminders(client, monkeypatch, bot):
    group_id, owner, friends = make_netflix_group(client)  # срок оплаты — 5-е число
    madina = tg_id(friends[1]["phone"])

    # 1 ноября счета выставились сами, участникам пришло сообщение
    assert run_daily(client, monkeypatch, date(2026, 11, 1)).json() == {
        "invoices": 3, "reminders": 0, "app_reminders": 0
    }
    assert "Новый счёт" in texts_to(bot, madina)[-1]
    payments = client.get(f"/groups/{group_id}/payments/2026-11", headers=owner["auth"]).json()
    assert len(payments["payments"]) == 3
    # Повторный запуск в тот же месяц ничего не дублирует
    assert run_daily(client, monkeypatch, date(2026, 11, 2)).json()["invoices"] == 0

    # Данияр перевёл — ему больше не напоминаем
    client.post(f"/payments/{payments['payments'][0]['id']}/sent", headers=friends[0]["auth"])
    # За день до срока — напоминание, в день срока — нет
    assert run_daily(client, monkeypatch, date(2026, 11, 4)).json()["reminders"] == 2
    assert "завтра" in texts_to(bot, madina)[-1]
    # Задачу запустили ещё раз в тот же день — второй раз не напоминаем
    assert run_daily(client, monkeypatch, date(2026, 11, 4)).json()["reminders"] == 0
    assert run_daily(client, monkeypatch, date(2026, 11, 5)).json()["reminders"] == 0
    # После срока — на 1-й, 4-й, 7-й… день просрочки
    assert run_daily(client, monkeypatch, date(2026, 11, 6)).json()["reminders"] == 2
    assert "просрочена" in texts_to(bot, madina)[-1]
    assert run_daily(client, monkeypatch, date(2026, 11, 7)).json()["reminders"] == 0
    assert run_daily(client, monkeypatch, date(2026, 11, 9)).json()["reminders"] == 2


def test_daily_skips_month_when_due_date_passed(client, monkeypatch):
    # Группу создали 20-го, а срок оплаты 5-го: счета начнутся со следующего месяца
    make_netflix_group(client)
    assert run_daily(client, monkeypatch, date(2026, 11, 20)).json()["invoices"] == 0
    assert run_daily(client, monkeypatch, date(2026, 12, 1)).json()["invoices"] == 3


def test_daily_needs_secret(client, monkeypatch):
    assert run_daily(client, monkeypatch, date(2026, 11, 1), secret="wrong").status_code == 403


def test_admin_stats_only_for_team(client, monkeypatch):
    """Статистику видят только номера команды (ADMIN_PHONES): аккаунты, приглашённые, группы."""
    owner = make_user(client, "Аружан", "+77010000001")
    stranger = make_user(client, "Данияр", "+77010000002")
    group = client.post(
        "/groups",
        json={
            "name": "Spotify",
            "service_name": "Spotify",
            "total_price": 3000,
            "billing_day": 5,
            "max_members": 3,
        },
        headers=owner["auth"],
    ).json()
    invite = {"name": "Мадина", "phone": "+77010000003"}  # приглашена, но ещё не входила
    client.post(f"/groups/{group['id']}/invite", json=invite, headers=owner["auth"])
    monkeypatch.setattr("app.main.ADMIN_PHONES", {"+77010000001"})

    assert client.get("/admin/stats").status_code == 401
    assert client.get("/admin/stats", headers=stranger["auth"]).status_code == 403
    stats = client.get("/admin/stats", headers=owner["auth"]).json()
    assert (stats["accounts"], stats["invited"], stats["groups"]) == (2, 1, 1)
    assert [(c["name"], c["groups"]) for c in stats["clients"]] == [("Данияр", 0), ("Аружан", 1)]
    # Ни дат регистрации, ни числа новых за неделю на страницу команды не отдаём
    assert "new_week" not in stats and "created" not in stats["clients"][0]


# ---------- Регистрация по почте ----------


def test_register_by_email(client, mails):
    """Данные → код из письма → аккаунт. Потом вход по почте и паролю."""
    data = {"name": "Аружан", "email": " Aruzhan@Example.COM ", "phone": "+77010000001", "password": PASSWORD}
    assert client.post("/register/email", json=data).status_code == 200
    assert mails[-1]["to"] == EMAIL  # почту храним маленькими буквами
    code = code_from(mails)
    assert code in mails[-1]["subject"]

    confirm = {"email": EMAIL, "code": code}
    assert client.post("/register/email/confirm", json={**confirm, "code": other_code(code)}).status_code == 400
    response = client.post("/register/email/confirm", json=confirm)
    assert response.status_code == 201
    user = response.json()["user"]
    assert (user["name"], user["email"], user["phone"]) == ("Аружан", EMAIL, "+77010000001")
    assert client.post("/register/email/confirm", json=confirm).status_code == 410  # код одноразовый

    assert client.post("/login/email", json={"email": "ARUZHAN@example.com", "password": PASSWORD}).status_code == 200
    assert client.post("/login/email", json={"email": EMAIL, "password": "wrong-password"}).status_code == 401


def test_email_registration_needs_free_email_and_phone(client, mails):
    """Номер не проверяется, поэтому занятый номер (есть в SubShare) не принимаем — как и занятую почту."""
    make_user(client, "Данияр", "+77010000002")  # уже вошёл через Telegram
    taken_phone = {"name": "Кто-то", "email": "someone@example.com", "phone": "+77010000002", "password": PASSWORD}
    assert client.post("/register/email", json=taken_phone).status_code == 409

    register_by_email(client, mails)
    taken_email = {"name": "Аружан", "email": EMAIL, "phone": "+77010000009", "password": PASSWORD}
    assert client.post("/register/email", json=taken_email).status_code == 409
    short_password = {**taken_email, "email": "new@example.com", "password": "1234567"}
    assert client.post("/register/email", json=short_password).status_code == 422


def test_email_code_limits(client, mails):
    """Новый код — не чаще раза в минуту; после 5 неверных попыток код сгорает."""
    data = {"name": "Аружан", "email": EMAIL, "phone": "+77010000001", "password": PASSWORD}
    assert client.post("/register/email", json=data).status_code == 200
    assert client.post("/register/email", json=data).status_code == 429
    assert len(mails) == 1

    code = code_from(mails)
    wrong = {"email": EMAIL, "code": other_code(code)}
    for _ in range(4):
        assert client.post("/register/email/confirm", json=wrong).status_code == 400
    assert client.post("/register/email/confirm", json=wrong).status_code == 410
    assert client.post("/register/email/confirm", json={"email": EMAIL, "code": code}).status_code == 410


def test_reset_forgotten_password(client, mails):
    """Забыли пароль: код на почту → новый пароль. Старый пароль и старые входы больше не действуют."""
    old = register_by_email(client, mails)
    assert client.post("/password/forgot", json={"email": "nobody@example.com"}).status_code == 404
    assert client.post("/password/forgot", json={"email": EMAIL}).status_code == 200

    reset = {"email": EMAIL, "code": code_from(mails), "password": "new-secret-1"}
    response = client.post("/password/reset", json=reset)
    assert response.status_code == 200
    assert client.get("/me", headers={"Authorization": f"Bearer {old['token']}"}).status_code == 401
    assert client.get("/me", headers={"Authorization": f"Bearer {response.json()['token']}"}).status_code == 200
    assert client.post("/login/email", json={"email": EMAIL, "password": PASSWORD}).status_code == 401
    assert client.post("/login/email", json={"email": EMAIL, "password": "new-secret-1"}).status_code == 200


# ---------- Чат группы ----------


def test_group_chat(client):
    group_id, owner, friends = make_netflix_group(client)
    daniyar, madina = friends[0], friends[1]
    url = f"/groups/{group_id}/messages"

    # Пустое или слишком длинное сообщение не отправить, пробелы по краям убираются
    assert client.post(url, json={"text": "   "}, headers=owner["auth"]).status_code == 422
    assert client.post(url, json={"text": "а" * 1001}, headers=owner["auth"]).status_code == 422
    sent = client.post(url, json={"text": " Всем привет! "}, headers=owner["auth"])
    assert sent.status_code == 201
    assert sent.json()["text"] == "Всем привет!"
    assert sent.json()["user_name"] == "Аружан"
    assert sent.json()["created_at"].endswith("Z")  # время UTC: приложение покажет его по своим часам
    client.post(url, json={"text": "Привет!"}, headers=daniyar["auth"])

    # Все участники видят сообщения по порядку — от старых к новым
    page = client.get(url, headers=madina["auth"]).json()
    assert [m["text"] for m in page["messages"]] == ["Всем привет!", "Привет!"]
    assert page["messages"][1]["user_id"] == daniyar["id"]
    assert page["has_more"] is False

    # Посторонний чат не видит и написать в него не может
    stranger = make_user(client, "Чужой", "+77010000009")
    assert client.get(url, headers=stranger["auth"]).status_code == 404
    assert client.post(url, json={"text": "Я тут"}, headers=stranger["auth"]).status_code == 404


def test_chat_counts_new_messages(client):
    group_id, owner, friends = make_netflix_group(client)
    daniyar, madina = friends[0], friends[1]
    url = f"/groups/{group_id}/messages"

    def unread(person):
        return client.get(f"/groups/{group_id}", headers=person["auth"]).json()["unread_messages"]

    client.post(url, json={"text": "Пароль поменялся"}, headers=owner["auth"])
    client.post(url, json={"text": "Какой новый?"}, headers=daniyar["auth"])
    # Свои сообщения новыми не считаются
    assert unread(owner) == 1
    assert unread(daniyar) == 1
    assert unread(madina) == 2
    assert client.get("/me/groups", headers=madina["auth"]).json()[0]["unread_messages"] == 2

    # Мадина открыла чат — новых сообщений нет, пока кто-нибудь снова не напишет
    client.get(url, headers=madina["auth"])
    assert unread(madina) == 0
    client.post(url, json={"text": "Напишу в личку"}, headers=owner["auth"])
    assert unread(madina) == 1


def test_new_member_reads_chat_history_without_new_messages(client):
    group_id, owner, friends = make_netflix_group(client)
    timur = friends[2]
    url = f"/groups/{group_id}/messages"
    client.delete(f"/groups/{group_id}/members/{timur['id']}", headers=owner["auth"])
    client.post(url, json={"text": "Ищем четвёртого"}, headers=owner["auth"])
    # Кто вышел из группы, чат больше не видит
    assert client.get(url, headers=timur["auth"]).status_code == 404

    # Вернулся — прошлые сообщения прочитать может, но новыми они не считаются
    invite = {"name": "Тимур", "phone": timur["phone"]}
    assert client.post(f"/groups/{group_id}/invite", json=invite, headers=owner["auth"]).status_code == 200
    assert client.get(f"/groups/{group_id}", headers=timur["auth"]).json()["unread_messages"] == 0
    assert chat_texts(client, group_id, timur) == ["Ищем четвёртого"]


def test_chat_history_by_pages(client, monkeypatch):
    monkeypatch.setattr("app.main.CHAT_PAGE", 3)
    group_id, owner, _ = make_netflix_group(client)
    url = f"/groups/{group_id}/messages"
    for i in range(1, 6):
        client.post(url, json={"text": f"Сообщение {i}"}, headers=owner["auth"])

    last = client.get(url, headers=owner["auth"]).json()
    assert [m["text"] for m in last["messages"]] == ["Сообщение 3", "Сообщение 4", "Сообщение 5"]
    assert last["has_more"] is True
    before = last["messages"][0]["id"]
    earlier = client.get(url, params={"before": before}, headers=owner["auth"]).json()
    assert [m["text"] for m in earlier["messages"]] == ["Сообщение 1", "Сообщение 2"]
    assert earlier["has_more"] is False


def test_who_can_delete_chat_message(client):
    group_id, owner, friends = make_netflix_group(client)
    daniyar, madina = friends[0], friends[1]
    url = f"/groups/{group_id}/messages"
    typo = client.post(url, json={"text": "Опечатка"}, headers=daniyar["auth"]).json()
    spam = client.post(url, json={"text": "Реклама"}, headers=madina["auth"]).json()

    # Чужое сообщение участник удалить не может, своё — может
    assert client.delete(f"{url}/{spam['id']}", headers=daniyar["auth"]).status_code == 403
    assert client.delete(f"{url}/{typo['id']}", headers=daniyar["auth"]).status_code == 204
    # Владелец группы может удалить любое сообщение в своей группе
    assert client.delete(f"{url}/{spam['id']}", headers=owner["auth"]).status_code == 204
    assert chat_texts(client, group_id, owner) == []
    assert client.delete(f"{url}/{spam['id']}", headers=owner["auth"]).status_code == 404

    # Сообщение из другой группы через свою группу не удалить
    other = client.post(
        "/groups",
        json={"name": "Музыка", "service_name": "Spotify", "total_price": 3630, "billing_day": 15, "max_members": 6},
        headers=daniyar["auth"],
    ).json()
    alien = client.post(f"/groups/{other['id']}/messages", json={"text": "Моя группа"}, headers=daniyar["auth"])
    assert client.delete(f"{url}/{alien.json()['id']}", headers=owner["auth"]).status_code == 404


def test_edit_chat_message(client):
    group_id, owner, friends = make_netflix_group(client)
    daniyar, madina = friends[0], friends[1]
    url = f"/groups/{group_id}/messages"
    sent = client.post(url, json={"text": "Перевёл 1500"}, headers=daniyar["auth"]).json()
    assert sent["edited"] is False

    # Автор исправил сообщение — у всех оно новое и с пометкой «изменено»
    fixed = client.patch(f"{url}/{sent['id']}", json={"text": " Перевёл 1500 ₸ "}, headers=daniyar["auth"])
    assert fixed.status_code == 200
    assert (fixed.json()["text"], fixed.json()["edited"]) == ("Перевёл 1500 ₸", True)
    seen = client.get(url, headers=madina["auth"]).json()["messages"]
    assert [(m["text"], m["edited"]) for m in seen] == [("Перевёл 1500 ₸", True)]

    # Чужое сообщение не меняет никто — даже владелец группы (он может только удалить)
    for person in (madina, owner):
        answer = client.patch(f"{url}/{sent['id']}", json={"text": "Не платил"}, headers=person["auth"])
        assert answer.status_code == 403
    assert chat_texts(client, group_id, owner) == ["Перевёл 1500 ₸"]
    # Пустой текст не принимается, несуществующее сообщение — 404
    assert client.patch(f"{url}/{sent['id']}", json={"text": "   "}, headers=daniyar["auth"]).status_code == 422
    assert client.patch(f"{url}/999", json={"text": "Привет"}, headers=daniyar["auth"]).status_code == 404


def test_reply_and_pin_in_group_chat(client):
    group_id, owner, friends = make_netflix_group(client)
    daniyar, madina = friends[0], friends[1]
    url = f"/groups/{group_id}/messages"
    question = client.post(url, json={"text": "Кто уже перевёл?"}, headers=owner["auth"]).json()

    # Ответ: в сообщении цитата — кто написал исходное и его текст
    answer = client.post(url, json={"text": "Я перевёл", "reply_to_id": question["id"]}, headers=daniyar["auth"])
    assert answer.status_code == 201
    answer = answer.json()
    assert answer["reply_to"]["id"] == question["id"]
    assert (answer["reply_to"]["user_name"], answer["reply_to"]["text"]) == ("Аружан", "Кто уже перевёл?")
    # Отвечать можно только на сообщение этого же чата
    assert client.post(url, json={"text": "Ответ", "reply_to_id": 999}, headers=daniyar["auth"]).status_code == 404

    # Закрепляет владелец группы, участник — нет
    assert client.post(f"{url}/{question['id']}/pin", headers=madina["auth"]).status_code == 403
    assert client.post(f"{url}/{question['id']}/pin", headers=owner["auth"]).status_code == 204
    assert client.get(url, headers=madina["auth"]).json()["pinned"]["text"] == "Кто уже перевёл?"
    # Закреплено одно сообщение: новое заменяет прежнее
    client.post(f"{url}/{answer['id']}/pin", headers=owner["auth"])
    assert client.get(url, headers=madina["auth"]).json()["pinned"]["id"] == answer["id"]

    # Исходное удалили — ответ помнит, на что отвечал, но цитаты больше нет
    client.delete(f"{url}/{question['id']}", headers=owner["auth"])
    page = client.get(url, headers=madina["auth"]).json()
    assert (page["messages"][0]["reply_to_id"], page["messages"][0]["reply_to"]) == (question["id"], None)
    # Открепили — вверху чата пусто
    assert client.delete(f"{url}/{answer['id']}/pin", headers=owner["auth"]).status_code == 204
    assert client.get(url, headers=madina["auth"]).json()["pinned"] is None


def test_chat_is_deleted_with_group(client, new_session):
    group_id, owner, _ = make_netflix_group(client)
    client.post(f"/groups/{group_id}/messages", json={"text": "Всем пока"}, headers=owner["auth"])
    assert client.delete(f"/groups/{group_id}", headers=owner["auth"]).status_code == 204
    assert count_rows(new_session, models.Message) == 0


# ---------- Оценки ----------


def test_rate_group_members(client):
    group_id, owner, friends = make_netflix_group(client)
    daniyar, madina, timur = friends

    # Пока никто никого не оценивал
    group = client.get(f"/groups/{group_id}", headers=owner["auth"]).json()
    assert member_in(group, daniyar)["rating"] is None
    assert member_in(group, daniyar)["ratings_count"] == 0
    assert member_in(group, daniyar)["my_stars"] is None

    assert rate(client, group_id, owner, daniyar, 5).status_code == 200
    group = rate(client, group_id, madina, daniyar, 4).json()
    assert member_in(group, daniyar)["rating"] == 4.5
    assert member_in(group, daniyar)["ratings_count"] == 2
    assert member_in(group, daniyar)["my_stars"] == 4  # свою оценку Мадина видит, чужую — нет

    # Оценку можно поменять — новой оценки при этом не появляется
    group = rate(client, group_id, madina, daniyar, 2).json()
    assert member_in(group, daniyar)["rating"] == 3.5
    assert member_in(group, daniyar)["ratings_count"] == 2
    # Средняя — с одним знаком после запятой: (5 + 2 + 4) / 3 = 3,67 → 3,7
    group = rate(client, group_id, timur, daniyar, 4).json()
    assert member_in(group, daniyar)["rating"] == 3.7
    group = client.get(f"/groups/{group_id}", headers=owner["auth"]).json()
    assert member_in(group, daniyar)["my_stars"] == 5

    # Свой рейтинг человек видит в профиле
    assert client.get("/me/rating", headers=daniyar["auth"]).json() == {"rating": 3.7, "ratings_count": 3}
    assert client.get("/me/rating", headers=madina["auth"]).json() == {"rating": None, "ratings_count": 0}


def test_rating_rules(client):
    group_id, owner, friends = make_netflix_group(client)
    daniyar = friends[0]
    stranger = make_user(client, "Чужой", "+77010000009")

    # Только от 1 до 5 звёзд
    assert rate(client, group_id, owner, daniyar, 0).status_code == 422
    assert rate(client, group_id, owner, daniyar, 6).status_code == 422
    # Себя оценить нельзя
    assert rate(client, group_id, daniyar, daniyar, 5).status_code == 400
    # Посторонний не оценит участника, а участник — человека не из своей группы
    assert rate(client, group_id, stranger, daniyar, 1).status_code == 404
    assert rate(client, group_id, owner, stranger, 1).status_code == 404


# ---------- Ссылка-приглашение ----------


def make_spotify_group(client, owner, max_members=3):
    """Группа Spotify за 3000 ₸, пока в ней только владелец."""
    data = {
        "name": "Музыка",
        "service_name": "Spotify",
        "total_price": 3000,
        "billing_day": 5,
        "max_members": max_members,
    }
    return client.post("/groups", json=data, headers=owner["auth"]).json()


def test_join_group_by_invite_link(client, bot):
    owner = make_user(client, "Аружан", "+77010000001")
    daniyar = make_user(client, "Данияр", "+77010000002")
    group = make_spotify_group(client, owner)
    url = f"/groups/{group['id']}/invite-link"

    # Ссылку делает владелец; повторный запрос даёт ту же ссылку, чужому группа не видна
    link = client.post(url, headers=owner["auth"]).json()
    assert link["url"].endswith(f"/app/join/{link['code']}")
    assert client.post(url, headers=owner["auth"]).json()["code"] == link["code"]
    assert client.post(url, headers=daniyar["auth"]).status_code == 404

    # Приглашение видно без входа: кто зовёт и какая будет доля
    invitation = client.get(f"/join/{link['code']}").json()
    assert invitation["owner_name"] == "Аружан"
    assert invitation["share"] == 1500  # 3000 ₸ на двоих
    assert (invitation["members_count"], invitation["max_members"]) == (1, 3)

    # Без входа вступить нельзя. Данияр входит и вступает сам — владельцу пишет бот
    assert client.post(f"/join/{link['code']}").status_code == 401
    joined = client.post(f"/join/{link['code']}", headers=daniyar["auth"])
    assert joined.status_code == 200
    assert [m["name"] for m in joined.json()["members"]] == ["Аружан", "Данияр"]
    assert "Данияр" in texts_to(bot, tg_id(owner["phone"]))[-1]
    # Нажал ещё раз — ничего не сломалось. Делать ссылку участник не может
    assert client.post(f"/join/{link['code']}", headers=daniyar["auth"]).json()["members_count"] == 2
    assert client.post(url, headers=daniyar["auth"]).status_code == 403

    # Новая ссылка: старая перестаёт работать
    new_link = client.post(f"{url}?reset=true", headers=owner["auth"]).json()
    assert new_link["code"] != link["code"]
    assert client.get(f"/join/{link['code']}").status_code == 404
    assert client.get(f"/join/{new_link['code']}").status_code == 200


def test_join_full_group_by_link(client):
    group_id, owner, _ = make_netflix_group(client)  # уже 4 из 4
    code = client.post(f"/groups/{group_id}/invite-link", headers=owner["auth"]).json()["code"]
    erlan = make_user(client, "Ерлан", "+77010000005")
    assert client.post(f"/join/{code}", headers=erlan["auth"]).status_code == 400
    assert client.get("/me/groups", headers=erlan["auth"]).json() == []


# ---------- «Напомнить» и письма ----------


def test_owner_reminds_debtor(client, monkeypatch, bot):
    group_id, owner, friends = make_netflix_group(client)
    daniyar, madina = friends[0], friends[1]
    monkeypatch.setattr("app.main.today_kz", lambda: date(2026, 11, 1))
    payments = client.post(f"/groups/{group_id}/payments/2026-11", headers=owner["auth"]).json()["payments"]
    first, second = payments[0], payments[1]  # Данияр и Мадина
    # Сегодня о новом счёте уже написали — напомнить можно только завтра
    assert first["reminded_today"] is True
    assert client.post(f"/payments/{first['id']}/remind", headers=owner["auth"]).status_code == 409

    monkeypatch.setattr("app.main.today_kz", lambda: date(2026, 11, 2))
    # Напомнить может только владелец
    assert client.post(f"/payments/{first['id']}/remind", headers=daniyar["auth"]).status_code == 403
    reminded = client.post(f"/payments/{first['id']}/remind", headers=owner["auth"])
    assert reminded.status_code == 200
    assert reminded.json()["reminded_today"] is True
    assert "Аружан напоминает" in texts_to(bot, tg_id(daniyar["phone"]))[-1]
    # Второй раз за день — нельзя
    assert client.post(f"/payments/{first['id']}/remind", headers=owner["auth"]).status_code == 409

    # О счёте, который участник уже отметил переведённым, не напоминают
    client.post(f"/payments/{second['id']}/sent", headers=madina["auth"])
    assert client.post(f"/payments/{second['id']}/remind", headers=owner["auth"]).status_code == 409


def test_cannot_remind_someone_who_never_signed_in(client):
    owner = make_user(client, "Аружан", "+77010000001")
    group = make_spotify_group(client, owner)
    friend = {"name": "Мадина", "phone": "+77010000003"}  # добавлена по номеру, ещё не входила
    client.post(f"/groups/{group['id']}/invite", json=friend, headers=owner["auth"])
    url = f"/groups/{group['id']}/payments/2026-11"
    payment = client.post(url, headers=owner["auth"]).json()["payments"][0]
    # Писать ей некуда — значит, и «напомнили сегодня» не показываем
    assert payment["reminded_today"] is False
    response = client.post(f"/payments/{payment['id']}/remind", headers=owner["auth"])
    assert response.status_code == 409
    assert "Мадина" in response.json()["detail"]


def test_email_accounts_get_reminders_by_email(client, monkeypatch, mails):
    owner = make_user(client, "Аружан", "+77010000001")
    dias = register_by_email(client, mails, email="dias@example.com", phone="+77010000002", name="Диас")
    group = make_spotify_group(client, owner)
    code = client.post(f"/groups/{group['id']}/invite-link", headers=owner["auth"]).json()["code"]
    client.post(f"/join/{code}", headers={"Authorization": f"Bearer {dias['token']}"})

    # 1 ноября счёт выставился сам — Диасу пришло письмо (Telegram у него нет)
    run_daily(client, monkeypatch, date(2026, 11, 1))
    assert mails[-1]["to"] == "dias@example.com"
    assert "Новый счёт" in mails[-1]["text"]
    # За день до срока — напоминание письмом
    assert run_daily(client, monkeypatch, date(2026, 11, 4)).json()["reminders"] == 1
    assert "завтра" in mails[-1]["text"]
    # Кнопка «Напомнить» у владельца — тоже письмом
    monkeypatch.setattr("app.main.today_kz", lambda: date(2026, 11, 5))
    url = f"/groups/{group['id']}/payments/2026-11"
    payment_id = client.get(url, headers=owner["auth"]).json()["payments"][0]["id"]
    assert client.post(f"/payments/{payment_id}/remind", headers=owner["auth"]).status_code == 200
    assert "Аружан напоминает" in mails[-1]["text"]


# ---------- Оплата приложения для Android ----------

KASPI = "+77019998877"  # номер команды для переводов в тестах
TEAM_PHONE = "+77010000009"  # номер из ADMIN_PHONES


@pytest.fixture
def paid_app(monkeypatch):
    """Приложение платное: задан номер Kaspi, есть команда, «сегодня» — 1 декабря 2026."""
    monkeypatch.setattr("app.main.KASPI_PHONE", KASPI)
    monkeypatch.setattr("app.main.KASPI_NAME", "Ержан Т.")
    monkeypatch.setattr("app.main.ADMIN_PHONES", {TEAM_PHONE})
    monkeypatch.setattr("app.main.today_kz", lambda: date(2026, 12, 1))


def test_app_is_free_without_kaspi_number(client):
    person = make_user(client, "Аружан", "+77010000001")
    assert client.get("/pricing").json()["enabled"] is False
    assert client.get("/me/app-access", headers=person["auth"]).json()["can_download"] is True
    assert client.post("/me/app-access/sent", headers=person["auth"]).status_code == 409


def test_pay_for_app_by_kaspi(client, bot, paid_app):
    team = make_user(client, "Команда", TEAM_PHONE)
    person = make_user(client, "Данияр", "+77010000002")

    # Цена видна без входа, номер для перевода — после входа. Без оплаты скачать нельзя
    assert client.get("/pricing").json() == {"enabled": True, "price": 490}
    access = client.get("/me/app-access", headers=person["auth"]).json()
    assert (access["kaspi_phone"], access["kaspi_name"]) == (KASPI, "Ержан Т.")
    assert access["can_download"] is False

    # «Я перевёл» — команде пишет бот, но скачать можно только после её подтверждения
    access = client.post("/me/app-access/sent", headers=person["auth"]).json()
    assert (access["can_download"], access["waiting"], access["paid_until"]) == (False, True, "2026-12-31")
    assert "490 ₸ от Данияр" in texts_to(bot, tg_id(TEAM_PHONE))[-1]
    # Пока команда не проверила перевод, второй отметить нельзя
    assert client.post("/me/app-access/sent", headers=person["auth"]).status_code == 409

    # Проверяет переводы только команда
    assert client.get("/admin/app-payments", headers=person["auth"]).status_code == 403
    payment_id = client.get("/admin/app-payments", headers=team["auth"]).json()["payments"][0]["id"]
    confirm_url = f"/admin/app-payments/{payment_id}/confirm"
    assert client.post(confirm_url, headers=person["auth"]).status_code == 403
    assert client.post(confirm_url, headers=team["auth"]).json()["status"] == "paid"
    assert "оплата получена" in texts_to(bot, tg_id(person["phone"]))[-1]
    assert client.get("/me/app-access", headers=person["auth"]).json()["can_download"] is True
    stats = client.get("/admin/app-payments", headers=team["auth"]).json()
    assert (stats["paid_count"], stats["paid_total"], stats["payers"], stats["waiting"]) == (1, 490, 1, 0)

    # Продлил раньше срока — новый месяц начнётся, когда кончится старый
    # и скачивать можно и дальше: прошлый месяц уже подтверждён
    access = client.post("/me/app-access/sent", headers=person["auth"]).json()
    assert (access["paid_until"], access["can_download"]) == ("2027-01-30", True)


def test_app_payment_not_found_in_kaspi(client, bot, paid_app):
    team = make_user(client, "Команда", TEAM_PHONE)
    person = make_user(client, "Данияр", "+77010000002")
    client.post("/me/app-access/sent", headers=person["auth"])
    payment_id = client.get("/admin/app-payments", headers=team["auth"]).json()["payments"][0]["id"]

    reject_url = f"/admin/app-payments/{payment_id}/reject"
    assert client.post(reject_url, headers=team["auth"]).json()["status"] == "rejected"
    assert "не нашли" in texts_to(bot, tg_id(person["phone"]))[-1]
    assert client.post(reject_url, headers=team["auth"]).status_code == 409  # уже проверили
    # Дни не засчитались, но перевод можно отметить снова
    access = client.get("/me/app-access", headers=person["auth"]).json()
    assert (access["can_download"], access["paid_until"], access["waiting"]) == (False, None, False)
    assert client.post("/me/app-access/sent", headers=person["auth"]).json()["waiting"] is True


def test_everyone_pays_for_app(client, paid_app):
    # С 13.12.2026 платят все — и те, у кого аккаунт был до появления оплаты
    person = make_user(client, "Аружан", "+77010000001")
    access = client.get("/me/app-access", headers=person["auth"]).json()
    assert "free" not in access
    assert (access["enabled"], access["can_download"], access["paid_until"]) == (True, False, None)
    assert client.post("/me/app-access/sent", headers=person["auth"]).json()["can_download"] is False


def test_daily_reminds_to_renew_app(client, monkeypatch, bot, paid_app):
    person = make_user(client, "Данияр", "+77010000002")
    client.post("/me/app-access/sent", headers=person["auth"])  # оплачено до 31 декабря

    assert run_daily(client, monkeypatch, date(2026, 12, 30)).json()["app_reminders"] == 0
    assert run_daily(client, monkeypatch, date(2026, 12, 31)).json()["app_reminders"] == 1
    assert "продлить" in texts_to(bot, tg_id(person["phone"]))[-1]
    # В тот же день второй раз не напоминаем
    assert run_daily(client, monkeypatch, date(2026, 12, 31)).json()["app_reminders"] == 0


def test_delete_account_with_app_payment(client, new_session, paid_app):
    person = make_user(client, "Данияр", "+77010000002")
    client.post("/me/app-access/sent", headers=person["auth"])
    assert client.delete("/me", headers=person["auth"]).status_code == 204
    assert count_rows(new_session, models.AppPayment) == 0


# ---------- Поиск людей и личные чаты ----------


def make_listing(client, person, **data):
    response = client.post("/listings", json=data, headers=person["auth"])
    assert response.status_code == 201, response.text
    return response.json()


def listings_for(client, person):
    """Лента анкет — как её видит person."""
    return client.get("/listings", headers=person["auth"]).json()


def write(client, person, to, text):
    """person пишет человеку to в личный чат."""
    return client.post(f"/chats/{to['id']}/messages", json={"text": text}, headers=person["auth"])


def bot_notes(bot, person, words):
    """Сообщения бота человеку, в которых есть words."""
    return [text for text in texts_to(bot, tg_id(person["phone"])) if words in text]


def test_listings_of_both_kinds(client):
    owner = make_user(client, "Аружан", "+77010000001")
    seeker = make_user(client, "Данияр", "+77010000002")
    group = make_spotify_group(client, owner)  # 3000 ₸, до 3 человек, пока в ней только владелец
    offer = make_listing(client, owner, kind="offer", group_id=group["id"], text="Ищу двоих")
    seek = make_listing(client, seeker, kind="seek", service_name="Netflix", text="Плачу вовремя")

    feed = listings_for(client, seeker)
    assert [item["id"] for item in feed] == [seek["id"], offer["id"]]  # сначала новые
    card = feed[1]
    assert (card["service_name"], card["user_name"], card["mine"]) == ("Spotify", "Аружан", False)
    assert card["rating"] is None and card["ratings_count"] == 0
    assert card["group"]["share"] == 1500  # новичок будет вторым: 3000 / 2
    assert (card["group"]["members_count"], card["group"]["max_members"]) == (1, 3)
    assert "phone" not in card  # телефона в анкете нет
    assert feed[0]["mine"] is True and feed[0]["group"] is None


def test_listing_rules(client):
    owner = make_user(client, "Аружан", "+77010000001")
    other = make_user(client, "Данияр", "+77010000002")
    group = make_spotify_group(client, owner)
    offer = {"kind": "offer", "group_id": group["id"]}
    # Чужую группу выставить нельзя, а у своей группы — только одна анкета
    assert client.post("/listings", json=offer, headers=other["auth"]).status_code == 404
    make_listing(client, owner, **offer)
    assert client.post("/listings", json=offer, headers=owner["auth"]).status_code == 409
    # «Ищу группу» — только с сервисом
    assert client.post("/listings", json={"kind": "seek"}, headers=other["auth"]).status_code == 400
    # Сменили сервис группы — анкета показывает новый
    client.patch(f"/groups/{group['id']}", json={"service_name": "YouTube Premium"}, headers=owner["auth"])
    assert listings_for(client, other)[0]["service_name"] == "YouTube Premium"


def test_full_group_listing_is_hidden(client):
    owner = make_user(client, "Аружан", "+77010000001")
    friend = make_user(client, "Данияр", "+77010000002")
    stranger = make_user(client, "Мадина", "+77010000003")
    group = make_spotify_group(client, owner, max_members=2)
    listing = make_listing(client, owner, kind="offer", group_id=group["id"])
    assert len(listings_for(client, stranger)) == 1
    client.post(
        f"/groups/{group['id']}/invite", json={"name": "Друг", "phone": friend["phone"]}, headers=owner["auth"]
    )
    # Мест нет — анкету видит только автор
    assert listings_for(client, stranger) == []
    assert [item["id"] for item in listings_for(client, owner)] == [listing["id"]]
    # Удалить можно только свою анкету
    assert client.delete(f"/listings/{listing['id']}", headers=stranger["auth"]).status_code == 404
    assert client.delete(f"/listings/{listing['id']}", headers=owner["auth"]).status_code == 204
    assert listings_for(client, owner) == []


def test_edit_listing(client, monkeypatch):
    owner = make_user(client, "Аружан", "+77010000001")
    seeker = make_user(client, "Данияр", "+77010000002")
    group = make_spotify_group(client, owner)
    offer = make_listing(client, owner, kind="offer", group_id=group["id"], text="Есть место")
    seek = make_listing(client, seeker, kind="seek", service_name="Netflix")

    # «Ищу группу»: можно поменять и сервис, и текст
    changed = client.patch(
        f"/listings/{seek['id']}", json={"service_name": "Spotify", "text": " Плачу вовремя "}, headers=seeker["auth"]
    )
    assert changed.status_code == 200
    assert (changed.json()["service_name"], changed.json()["text"]) == ("Spotify", "Плачу вовремя")
    # Анкета группы: только текст — сервис берётся из самой группы
    text_only = client.patch(f"/listings/{offer['id']}", json={"text": "Осталось два места"}, headers=owner["auth"])
    assert text_only.json()["text"] == "Осталось два места"
    service = client.patch(f"/listings/{offer['id']}", json={"service_name": "Netflix"}, headers=owner["auth"])
    assert service.status_code == 400
    # Чужую анкету не изменить, пустой сервис не принимается
    assert client.patch(f"/listings/{seek['id']}", json={"text": "Чужое"}, headers=owner["auth"]).status_code == 404
    assert client.patch(f"/listings/{seek['id']}", json={"service_name": " "}, headers=seeker["auth"]).status_code == 422
    # Новое видят все
    seen = {listing["id"]: (listing["service_name"], listing["text"]) for listing in listings_for(client, owner)}
    assert seen[seek["id"]] == ("Spotify", "Плачу вовремя")
    # Свои анкеты приходят всегда — даже если новых чужих больше, чем помещается в список
    monkeypatch.setattr("app.main.LISTINGS_LIMIT", 1)
    assert {listing["id"] for listing in listings_for(client, owner)} == {offer["id"], seek["id"]}


def test_private_chat_from_listing(client, bot):
    owner = make_user(client, "Аружан", "+77010000001")
    seeker = make_user(client, "Данияр", "+77010000002")
    group = make_spotify_group(client, owner)
    make_listing(client, owner, kind="offer", group_id=group["id"])
    # Автору анкеты можно написать первым
    assert write(client, seeker, owner, "Здравствуйте! Место ещё есть?").status_code == 201
    assert write(client, seeker, owner, "Могу платить сразу").status_code == 201
    # Бот сообщил один раз: пока владелец не прочитал, больше не пишет
    notes = bot_notes(bot, owner, "пишет вам")
    assert len(notes) == 1 and "Место ещё есть?" in notes[0]
    assert client.get("/chats/unread", headers=owner["auth"]).json() == {"count": 2}
    preview = client.get("/chats", headers=owner["auth"]).json()[0]
    assert (preview["user_name"], preview["unread"], preview["last_text"]) == ("Данияр", 2, "Могу платить сразу")

    # Владелец открыл переписку — всё прочитано
    chat = client.get(f"/chats/{seeker['id']}", headers=owner["auth"]).json()
    assert [m["text"] for m in chat["messages"]] == ["Здравствуйте! Место ещё есть?", "Могу платить сразу"]
    assert chat["user"]["name"] == "Данияр" and chat["can_write"] is True
    assert chat["messages"][0]["from_me"] is False
    assert client.get("/chats/unread", headers=owner["auth"]).json() == {"count": 0}
    # Прочитал — о следующем сообщении бот напишет снова
    write(client, seeker, owner, "Жду ответа")
    assert len(bot_notes(bot, owner, "пишет вам")) == 2
    # Ответить можно и без анкеты: переписка уже есть
    assert write(client, owner, seeker, "Да, есть").status_code == 201


def test_cannot_message_people_without_listing(client):
    first = make_user(client, "Аружан", "+77010000001")
    second = make_user(client, "Данияр", "+77010000002")
    assert write(client, first, second, "Привет").status_code == 404
    assert client.get(f"/chats/{second['id']}", headers=first["auth"]).status_code == 404
    assert write(client, first, first, "Привет").status_code == 400


def test_write_by_phone(client, bot):
    first = make_user(client, "Аружан", "+77010000001")
    second = make_user(client, "Данияр", "+77010000002")

    def by_phone(phone, text="Привет! Это Аружан из группы Netflix"):
        return client.post("/chats/by-phone", json={"phone": phone, "text": text}, headers=first["auth"])

    # Анкеты у Данияра нет, но Аружан знает его номер — переписка начинается, бот ему пишет
    response = by_phone("+77010000002")
    assert response.status_code == 201
    assert (response.json()["id"], response.json()["name"]) == (second["id"], "Данияр")
    assert len(bot_notes(bot, second, "пишет вам")) == 1

    # Дальше — обычная переписка: Данияр её видит и может ответить
    chat = client.get(f"/chats/{first['id']}", headers=second["auth"]).json()
    assert [m["text"] for m in chat["messages"]] == ["Привет! Это Аружан из группы Netflix"]
    assert write(client, second, first, "Привет!").status_code == 201

    # Номера нет в SubShare — 404, свой номер — 400, номер не в формате +7XXXXXXXXXX — 422
    assert by_phone("+77019999999").status_code == 404
    assert by_phone("+77010000001").status_code == 400
    assert by_phone("8 701 000 00 02").status_code == 422

    # Данияр заблокировал Аружан — по номеру ей тоже не написать
    assert client.post(f"/users/{first['id']}/block", headers=second["auth"]).status_code == 204
    assert by_phone("+77010000002").status_code == 403


def test_owner_invites_from_chat(client, bot):
    owner = make_user(client, "Аружан", "+77010000001")
    seeker = make_user(client, "Данияр", "+77010000002")
    group = make_spotify_group(client, owner)
    make_listing(client, seeker, kind="seek", service_name="Spotify")
    invite_path = f"/chats/{seeker['id']}/invite"
    answer = client.post(invite_path, json={"group_id": group["id"]}, headers=owner["auth"])
    assert answer.status_code == 201
    invite = answer.json()
    assert invite["invitation"]["share"] == 1500 and invite["joined"] is False
    assert bot_notes(bot, seeker, "приглашает вас в группу «Музыка»")

    # Вступить может только приглашённый
    join = f"/chats/messages/{invite['id']}/join"
    assert client.post(join, headers=owner["auth"]).status_code == 404
    joined = client.post(join, headers=seeker["auth"])
    assert joined.status_code == 200
    assert member_in(joined.json(), seeker)["share"] == 1500
    assert bot_notes(bot, owner, "новый участник — Данияр")
    chat = client.get(f"/chats/{owner['id']}", headers=seeker["auth"]).json()
    assert chat["messages"][-1]["joined"] is True
    # Второй раз пригласить нельзя — он уже в группе
    assert client.post(invite_path, json={"group_id": group["id"]}, headers=owner["auth"]).status_code == 409

    # Группу удалили — приглашение больше не действует
    client.delete(f"/groups/{group['id']}", headers=owner["auth"])
    chat = client.get(f"/chats/{owner['id']}", headers=seeker["auth"]).json()
    assert chat["messages"][-1]["invitation"] is None
    assert client.post(join, headers=seeker["auth"]).status_code == 404


def test_edit_and_delete_private_messages(client):
    owner = make_user(client, "Аружан", "+77010000001")
    seeker = make_user(client, "Данияр", "+77010000002")
    stranger = make_user(client, "Мадина", "+77010000003")
    group = make_spotify_group(client, owner)
    make_listing(client, owner, kind="offer", group_id=group["id"])
    hello = write(client, seeker, owner, "Здравствуйте! Место ещё есть?").json()
    typo = write(client, seeker, owner, "Могу платить сарзу").json()

    def edit(person, message, text):
        return client.patch(f"/chats/messages/{message['id']}", json={"text": text}, headers=person["auth"])

    def remove(person, message):
        return client.delete(f"/chats/messages/{message['id']}", headers=person["auth"])

    # Тот же текст — пометки нет; новый текст — «изменено», и собеседник видит новый
    assert edit(seeker, hello, hello["text"]).json()["edited"] is False
    fixed = edit(seeker, typo, "Могу платить сразу")
    assert fixed.status_code == 200 and fixed.json()["edited"] is True
    chat = client.get(f"/chats/{seeker['id']}", headers=owner["auth"]).json()
    assert [(m["text"], m["edited"]) for m in chat["messages"]] == [
        ("Здравствуйте! Место ещё есть?", False),
        ("Могу платить сразу", True),
    ]

    # Сообщение собеседника не изменить и не удалить, а чужую переписку даже не видно
    assert edit(owner, typo, "Не плачу").status_code == 403
    assert remove(owner, typo).status_code == 403
    assert remove(stranger, typo).status_code == 404

    # Своё сообщение автор удаляет — оно пропадает у обоих
    assert remove(seeker, hello).status_code == 204
    chat = client.get(f"/chats/{seeker['id']}", headers=owner["auth"]).json()
    assert [m["text"] for m in chat["messages"]] == ["Могу платить сразу"]
    assert remove(seeker, hello).status_code == 404

    # Приглашение изменить нельзя, а удалённое больше не действует
    invite = client.post(f"/chats/{seeker['id']}/invite", json={"group_id": group["id"]}, headers=owner["auth"]).json()
    assert edit(owner, invite, "Привет").status_code == 400
    assert remove(owner, invite).status_code == 204
    assert client.post(f"/chats/messages/{invite['id']}/join", headers=seeker["auth"]).status_code == 404

    # При блокировке менять сообщения нельзя, а удалить своё — можно
    client.post(f"/users/{seeker['id']}/block", headers=owner["auth"])
    assert edit(seeker, typo, "Ещё раз").status_code == 403
    assert remove(seeker, typo).status_code == 204


def test_reply_and_pin_in_private_chat(client):
    owner = make_user(client, "Аружан", "+77010000001")
    seeker = make_user(client, "Данияр", "+77010000002")
    stranger = make_user(client, "Мадина", "+77010000003")
    make_listing(client, owner, kind="seek", service_name="Spotify")
    make_listing(client, stranger, kind="seek", service_name="Netflix")
    question = write(client, seeker, owner, "Какой сервис ищете?").json()

    def reply(person, to, text, reply_to_id):
        data = {"text": text, "reply_to_id": reply_to_id}
        return client.post(f"/chats/{to['id']}/messages", json=data, headers=person["auth"])

    def pinned(person, other):
        return client.get(f"/chats/{other['id']}", headers=person["auth"]).json()["pinned"]

    answer = reply(owner, seeker, "Spotify", question["id"]).json()
    assert (answer["reply_to"]["user_name"], answer["reply_to"]["text"]) == ("Данияр", "Какой сервис ищете?")
    # Ответить можно только на сообщение из этой же переписки
    alien = write(client, seeker, stranger, "Привет").json()
    assert reply(owner, seeker, "Ответ", alien["id"]).status_code == 404

    # Закрепить может любой из двоих; закреплённое видят оба, новое заменяет прежнее
    assert client.post(f"/chats/messages/{question['id']}/pin", headers=owner["auth"]).status_code == 204
    assert pinned(seeker, owner)["text"] == "Какой сервис ищете?"
    assert client.post(f"/chats/messages/{answer['id']}/pin", headers=seeker["auth"]).status_code == 204
    assert pinned(owner, seeker)["id"] == answer["id"]
    # Закреп в другой переписке этот не трогает, а чужую переписку не закрепить
    client.post(f"/chats/messages/{alien['id']}/pin", headers=seeker["auth"])
    assert pinned(owner, seeker)["id"] == answer["id"]
    assert client.post(f"/chats/messages/{answer['id']}/pin", headers=stranger["auth"]).status_code == 404

    # При блокировке закреплять нельзя, а открепить можно
    client.post(f"/users/{seeker['id']}/block", headers=owner["auth"])
    assert client.post(f"/chats/messages/{question['id']}/pin", headers=seeker["auth"]).status_code == 403
    assert client.delete(f"/chats/messages/{answer['id']}/pin", headers=seeker["auth"]).status_code == 204
    assert pinned(seeker, owner) is None


def test_block_stops_messages_and_hides_listings(client):
    person = make_user(client, "Аружан", "+77010000001")
    pest = make_user(client, "Спамер", "+77010000002")
    make_listing(client, person, kind="seek", service_name="Netflix")
    make_listing(client, pest, kind="seek", service_name="Spotify")
    write(client, pest, person, "Купи аккаунт")
    assert client.post(f"/users/{pest['id']}/block", headers=person["auth"]).status_code == 204

    # Писать нельзя в обе стороны, анкет друг друга не видно
    assert write(client, pest, person, "Ну купи").status_code == 403
    assert write(client, person, pest, "Нет").status_code == 403
    assert [item["user_name"] for item in listings_for(client, person)] == ["Аружан"]
    assert [item["user_name"] for item in listings_for(client, pest)] == ["Спамер"]
    chat = client.get(f"/chats/{pest['id']}", headers=person["auth"]).json()
    assert chat["blocked_by_me"] is True and chat["can_write"] is False

    # Разблокировал — снова можно
    assert client.delete(f"/users/{pest['id']}/block", headers=person["auth"]).status_code == 204
    assert write(client, pest, person, "Извините").status_code == 201


def test_report_listing_to_team(client, bot, monkeypatch):
    monkeypatch.setattr("app.main.ADMIN_PHONES", {TEAM_PHONE})
    admin = make_user(client, "Команда", TEAM_PHONE)
    author = make_user(client, "Продавец", "+77010000001")
    victim = make_user(client, "Данияр", "+77010000002")
    listing = make_listing(client, author, kind="seek", service_name="Netflix", text="Продаю аккаунты")
    report = {"user_id": author["id"], "listing_id": listing["id"], "reason": "fraud"}
    assert client.post("/reports", json=report, headers=victim["auth"]).status_code == 204
    assert client.post("/reports", json=report, headers=victim["auth"]).status_code == 204  # повтор
    notes = bot_notes(bot, admin, "жалоба")
    assert len(notes) == 1 and "мошенничество" in notes[0]

    # Жалобы видит только команда
    assert client.get("/admin/reports", headers=victim["auth"]).status_code == 403
    reports = client.get("/admin/reports", headers=admin["auth"]).json()
    assert len(reports) == 1
    assert "Продаю аккаунты" in reports[0]["details"] and reports[0]["listing_id"] == listing["id"]
    # Команда удалила анкету — жалоба разобрана
    assert client.delete(f"/admin/listings/{listing['id']}", headers=admin["auth"]).status_code == 204
    assert listings_for(client, victim) == []
    reports = client.get("/admin/reports", headers=admin["auth"]).json()
    assert reports[0]["resolved"] is True and reports[0]["listing_id"] is None


def test_report_from_chat_keeps_messages(client, monkeypatch):
    monkeypatch.setattr("app.main.ADMIN_PHONES", {TEAM_PHONE})
    admin = make_user(client, "Команда", TEAM_PHONE)
    person = make_user(client, "Аружан", "+77010000001")
    rude = make_user(client, "Грубиян", "+77010000002")
    make_listing(client, person, kind="seek", service_name="Netflix")
    write(client, rude, person, "Грубое сообщение")
    report = {"user_id": rude["id"], "reason": "rude"}
    assert client.post("/reports", json=report, headers=person["auth"]).status_code == 204
    found = client.get("/admin/reports", headers=admin["auth"]).json()[0]
    assert found["details"] == "Грубое сообщение" and found["listing_id"] is None
    assert client.post(f"/admin/reports/{found['id']}/resolve", headers=admin["auth"]).status_code == 204
    assert client.get("/admin/reports", headers=admin["auth"]).json()[0]["resolved"] is True


def test_delete_account_with_listings_and_chats(client, new_session):
    owner = make_user(client, "Аружан", "+77010000001")
    seeker = make_user(client, "Данияр", "+77010000002")
    group = make_spotify_group(client, owner)
    make_listing(client, owner, kind="offer", group_id=group["id"])
    make_listing(client, seeker, kind="seek", service_name="Spotify")
    write(client, seeker, owner, "Привет")
    client.post(f"/chats/{seeker['id']}/invite", json={"group_id": group["id"]}, headers=owner["auth"])
    client.post(f"/users/{owner['id']}/block", headers=seeker["auth"])
    client.post("/reports", json={"user_id": owner["id"], "reason": "spam"}, headers=seeker["auth"])

    assert client.delete("/me", headers=owner["auth"]).status_code == 204
    for model in (models.DirectMessage, models.Block, models.Report):
        assert count_rows(new_session, model) == 0
    assert count_rows(new_session, models.Listing) == 1  # анкета второго человека осталась


# ---------- Отзывы ----------


def test_feedback_from_guest_and_user(client, bot, monkeypatch):
    monkeypatch.setattr("app.main.ADMIN_PHONES", {TEAM_PHONE})
    monkeypatch.setattr("app.main.feedback_times", {})
    team = make_user(client, "Команда", TEAM_PHONE)
    person = make_user(client, "Данияр", "+77010000002")

    # Гость сайта оставляет отзыв без входа — команде пишет бот
    guest = {"stars": 5, "text": "Удобно искать людей", "contact": "@daniyar", "source": "site"}
    assert client.post("/feedback", json=guest).status_code == 204
    assert "★★★★★ от гость сайта (@daniyar)" in texts_to(bot, tg_id(TEAM_PHONE))[-1]
    # Из приложения — с именем автора
    mine = {"stars": 3, "text": "Добавьте тёмную тему", "source": "app"}
    assert client.post("/feedback", json=mine, headers=person["auth"]).status_code == 204
    assert "★★★☆☆ от Данияр" in texts_to(bot, tg_id(TEAM_PHONE))[-1]
    # Оценка — только от 1 до 5
    assert client.post("/feedback", json={"stars": 6, "source": "site"}).status_code == 422

    # Отзывы видит только команда: сколько их, средняя оценка, новые сверху
    assert client.get("/admin/feedback", headers=person["auth"]).status_code == 403
    data = client.get("/admin/feedback", headers=team["auth"]).json()
    assert (data["count"], data["average"]) == (2, 4.0)
    assert [(f["stars"], f["user_name"], f["contact"]) for f in data["items"]] == [
        (3, "Данияр", ""),
        (5, None, "@daniyar"),
    ]

    # Удалил аккаунт — его отзыв удалился, а отзыв гостя остался
    assert client.delete("/me", headers=person["auth"]).status_code == 204
    assert client.get("/admin/feedback", headers=team["auth"]).json()["count"] == 1


def test_feedback_spam_limit(client, monkeypatch):
    monkeypatch.setattr("app.main.feedback_times", {})
    for _ in range(5):
        assert client.post("/feedback", json={"stars": 4, "source": "site"}).status_code == 204
    assert client.post("/feedback", json={"stars": 4, "source": "site"}).status_code == 429


def test_security_headers(client):
    headers = client.get("/pricing").headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
