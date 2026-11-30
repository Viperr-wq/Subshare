"""
Заполняет базу демонстрационными данными.

Запуск:  python seed.py

Демо-вход в приложение: телефон +7 701 000 00 01, пароль demo2026.
У остальных демо-пользователей (+7 701 000 00 02 … 06) пароль тот же.
Ещё 20 тестовых пользователей («Тест 1» … «Тест 20», +7 701 000 00 07 … 26, пароль тот же):
на них видно, как выглядит длинный список — например, в статистике для команды (admin.html).
В группах они не состоят — кроме «Тест 1», «Тест 2» и «Тест 3» (группа Apple Music из «Поиска»).

Создаётся пример из описания идеи — Netflix за 6000 ₸ на 4 человека — и ещё
несколько групп, чтобы в приложении были видны все ситуации:
  - Netflix и Яндекс Плюс — Аружан владелец (в Яндекс Плюс счета ещё не выставлены);
  - Spotify — Аружан участник, доля ещё не оплачена;
  - YouTube Premium — Аружан участник, доля уже оплачена.
В чатах Netflix и Spotify есть сообщения (у Аружан они новые), а участники
поставили друг другу оценки.

«Поиск людей»: у Аружан анкета «ищу участников» для Яндекс Плюс, у «Тест 1» — для своей
группы Apple Music, «Тест 4», «Тест 5» и «Тест 6» ищут группу. В «Чатах» у Аружан две
переписки: с «Тест 4» (в ней уже есть приглашение в Яндекс Плюс) и новая — от «Тест 5».

Если в базе уже есть пользователи, скрипт ничего не делает. Поэтому его можно
запускать при каждом старте сервера на хостинге: демо-данные появятся только
в пустой базе.
"""

from datetime import date, datetime, timedelta, timezone

from app import models
from app.database import Base, SessionLocal, engine
from app.logic import due_date_for, hash_password, split_price, utcnow

# Пароль всех демо-пользователей. С ним входит кнопка «Посмотреть демо» в приложении.
DEMO_PASSWORD = "demo2026"


def make_group(db, name, service_name, total_price, billing_day, max_members, owner, members):
    """Создаёт группу: владелец — первый участник, остальные — в порядке списка."""
    group = models.SubscriptionGroup(
        name=name,
        service_name=service_name,
        total_price=total_price,
        billing_day=billing_day,
        max_members=max_members,
        owner_id=owner.id,
    )
    for user in [owner, *members]:
        group.memberships.append(models.Membership(user_id=user.id))
    db.add(group)
    db.flush()  # чтобы у группы появился id
    return group


def bill(group, period, paid_by=()):
    """Выставляет счета за месяц всем, кроме владельца. paid_by — кто уже оплатил."""
    shares = split_price(group.total_price, len(group.memberships))
    due = due_date_for(period, group.billing_day)
    paid_ids = {user.id for user in paid_by}
    for membership, share in zip(group.memberships, shares):
        if membership.user_id == group.owner_id:
            continue
        payment = models.Payment(
            user_id=membership.user_id, period=period, amount=share, due_date=due
        )
        if membership.user_id in paid_ids:
            payment.status = models.PAYMENT_PAID
            payment.paid_at = datetime.now(timezone.utc)
        group.payments.append(payment)


def chat(group, lines, hours_ago):
    """Сообщения в чате группы: lines — пары (кто, текст). Первое — hours_ago часов назад."""
    start = utcnow() - timedelta(hours=hours_ago)
    for i, (user, text) in enumerate(lines):
        group.messages.append(
            models.Message(user_id=user.id, text=text, created_at=start + timedelta(minutes=9 * i))
        )


def listing(db, user, wanted, text=""):
    """Анкета «Поиска людей». wanted — группа (анкета «есть группа, ищу участников»)
    или название сервиса (анкета «ищу группу»)."""
    if isinstance(wanted, models.SubscriptionGroup):
        db.add(
            models.Listing(
                user_id=user.id,
                kind=models.LISTING_OFFER,
                service_name=wanted.service_name,
                text=text,
                group_id=wanted.id,
            )
        )
    else:
        db.add(models.Listing(user_id=user.id, kind=models.LISTING_SEEK, service_name=wanted, text=text))


def direct_chat(db, lines, hours_ago):
    """Личная переписка: тройки (кто, кому, текст или группа — тогда это приглашение в неё).
    Первое сообщение — hours_ago часов назад. Сообщение прочитано, если получатель потом ответил.
    Возвращает сообщения по порядку."""
    start = utcnow() - timedelta(hours=hours_ago)
    messages = []
    for i, (sender, recipient, content) in enumerate(lines):
        message = models.DirectMessage(
            from_user_id=sender.id,
            to_user_id=recipient.id,
            is_read=any(later[0] is recipient for later in lines[i + 1 :]),
            created_at=start + timedelta(minutes=7 * i),
        )
        if isinstance(content, models.SubscriptionGroup):
            message.invite_group_id = content.id
        else:
            message.text = content
        db.add(message)
        messages.append(message)
    return messages


def rate(db, ratings):
    """Оценки: тройки (кто оценил, кого, сколько звёзд)."""
    for author, member, stars in ratings:
        db.add(models.Rating(from_user_id=author.id, to_user_id=member.id, stars=stars))


def main():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()

    if db.query(models.User).count() > 0:
        print("В базе уже есть данные — демо-данные не добавляю.")
        print("Чтобы начать заново на компьютере, удалите файл subshare.db.")
        db.close()
        return

    # Пароль у всех один, поэтому и хеш считаем один раз (на хостинге это заметно быстрее)
    password_hash = hash_password(DEMO_PASSWORD)
    aruzhan = models.User(name="Артем", phone="+77010000001", password_hash=password_hash)
    daniyar = models.User(name="1", phone="+77010000002", password_hash=password_hash)
    madina = models.User(name="2", phone="+77010000003", password_hash=password_hash)
    timur = models.User(name="3", phone="+77010000004", password_hash=password_hash)
    aliya = models.User(name="4", phone="+77010000005", password_hash=password_hash)
    erlan = models.User(name="5", phone="+77010000006", password_hash=password_hash)
    db.add_all([aruzhan, daniyar, madina, timur, aliya, erlan])
    # 20 тестовых пользователей — для проверки длинного списка
    testers = []
    for n in range(1, 21):
        phone = f"+770100000{n + 6:02d}"  # +77010000007 … +77010000026
        testers.append(models.User(name=f"Тест {n}", phone=phone, password_hash=password_hash))
    db.add_all(testers)
    db.flush()  # чтобы у пользователей появились id

    period = date.today().strftime("%Y-%m")

    # Цены — как в Казахстане на октябрь 2026 года (примерно, сервисы их меняют).
    # Пример из описания идеи: Netflix 6000 ₸ на 4 человека — по 1500 ₸. Данияр уже оплатил.
    netflix = make_group(
        db,
        name="Netflix с друзьями",
        service_name="Netflix",
        total_price=6000,
        billing_day=5,
        max_members=4,
        owner=aruzhan,
        members=[daniyar, madina, timur],
    )
    bill(netflix, period, paid_by=[daniyar])

    spotify = make_group(
        db,
        name="Музыка на всех",
        service_name="Spotify",
        total_price=3630,  # Spotify Family: $7,99 ≈ 3 630 ₸, до 6 человек
        billing_day=15,
        max_members=6,
        owner=daniyar,
        members=[aruzhan, madina, aliya, erlan],
    )
    bill(spotify, period, paid_by=[madina, aliya])

    youtube = make_group(
        db,
        name="YouTube без рекламы",
        service_name="YouTube Premium",
        total_price=5000,  # семейная подписка: 5 000 ₸, до 6 человек
        billing_day=20,
        max_members=6,
        owner=madina,
        members=[aruzhan, timur],
    )
    bill(youtube, period, paid_by=[aruzhan])

    # Здесь счета за месяц ещё не выставлены — это можно показать в приложении
    plus = make_group(
        db,
        name="Плюс для семьи",
        service_name="Яндекс Плюс",
        total_price=2499,  # до 4 человек
        billing_day=10,
        max_members=4,
        owner=aruzhan,
        members=[timur, aliya],
    )

    chat(
        netflix,
        [
            (aruzhan, "Договорились: платим до 5-го числа, переводом на Kaspi по моему номеру"),
            (aruzhan, "Всем привет! Счета за этот месяц уже выставлены"),
            (daniyar, "Перевёл через Kaspi"),
            (madina, "Переведу сегодня вечером"),
        ],
        hours_ago=3,
    )
    # Правило группы владелец закрепил, а Мадина ответила на сообщение о счетах
    db.flush()  # чтобы у сообщений появились id
    rule, bills, _, evening = netflix.messages
    rule.pinned_at = utcnow()
    evening.reply_to_id = bills.id
    chat(spotify, [(daniyar, "Напоминаю: за Spotify — до 15-го числа")], hours_ago=1)
    rate(
        db,
        [
            (daniyar, aruzhan, 5),
            (madina, aruzhan, 5),
            (timur, aruzhan, 4),
            (aruzhan, daniyar, 5),
            (madina, daniyar, 4),
            (aruzhan, timur, 4),
        ],
    )

    # Поиск людей. «Тест 1» — владелец группы Apple Music, в ней ещё трое могут вступить
    music = make_group(
        db,
        name="Музыка для своих",
        service_name="Apple Music",
        total_price=2990,  # семейная подписка, до 6 человек
        billing_day=12,
        max_members=6,
        owner=testers[0],
        members=[testers[1], testers[2]],
    )
    rate(db, [(testers[1], testers[0], 5), (testers[2], testers[0], 4)])
    listing(db, testers[5], "Spotify")
    listing(db, testers[4], "Netflix", "Хочу смотреть Netflix в хорошем качестве, долю переведу через Kaspi.")
    listing(db, testers[3], "Яндекс Плюс", "Ищу место в семейной подписке, перевожу вовремя.")
    listing(db, testers[0], music, "Ищем ещё троих. Счета приходят в начале месяца, платим до 12-го.")
    listing(db, aruzhan, plus, "Одно место свободно — нужен кто-то, кто платит вовремя.")
    question, answer, _ = direct_chat(
        db,
        [
            (testers[3], aruzhan, "Здравствуйте! Место в Яндекс Плюс ещё свободно?"),
            (aruzhan, testers[3], "Да, свободно. Сейчас пришлю приглашение"),
            (aruzhan, testers[3], plus),
        ],
        hours_ago=5,
    )
    db.flush()
    answer.reply_to_id = question.id  # Аружан ответила на вопрос — над ответом будет цитата
    direct_chat(
        db,
        [
            (testers[4], aruzhan, "Добрый день!"),
            (testers[4], aruzhan, "Если в Netflix освободится место — напишите, пожалуйста"),
        ],
        hours_ago=1,
    )

    db.commit()
    print(f"Готово! Демо-данные созданы, счета выставлены за {period}.")
    print(f"Вход в приложение: телефон +7 701 000 00 01, пароль {DEMO_PASSWORD}.")
    print("Ещё 20 тестовых пользователей: +7 701 000 00 07 … 26.")
    print("Проверить API: http://127.0.0.1:8000/docs — POST /login, затем кнопка Authorize.")
    db.close()


if __name__ == "__main__":
    main()
