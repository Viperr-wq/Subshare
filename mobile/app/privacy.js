// Политика конфиденциальности на трёх языках. Ссылки на неё — на экране входа и в профиле.
// Меняете текст — поменяйте его во всех трёх языках и обновите дату.
import { Document } from "../components/Document";
import { getLanguage } from "../lib/i18n";

const TEXT = {
  ru: {
    title: "Политика конфиденциальности SubShare",
    intro:
      "Действует с 13 декабря 2026 года. SubShare — приложение для учёта совместной оплаты подписок, учебный проект команды SubShare (Казахстан). Пользуясь приложением, вы соглашаетесь на обработку ваших данных так, как описано ниже.",
    sections: [
      [
        "Какие данные мы храним",
        "Имя и номер телефона из вашего Telegram (вы сами делитесь ими при входе) и id в Telegram — или, если вы регистрируетесь по почте, имя, номер, адрес почты и пароль (храним только его хеш — по нему пароль не узнать); выбранный язык; ваши группы, доли, счета и отметки об оплате; сообщения в чатах групп и оценки, которые участники ставят друг другу; ваши анкеты в «Поиске людей», личные сообщения, блокировки и жалобы; имена и номера людей, которых вы добавляете в группы; если вы платите за приложение для Android — сумму, дату и результат проверки перевода; ваши отзывы о SubShare.",
      ],
      [
        "Зачем",
        "Чтобы вы могли войти, чтобы считать доли и выставлять счета, показывать участникам, кому и сколько переводить, присылать напоминания в Telegram или на почту, чтобы участники группы могли переписываться в её чате и чтобы через анкеты и личные чаты можно было найти, с кем разделить подписку. Рекламы нет, данные мы не продаём.",
      ],
      [
        "Кто видит ваши данные",
        "Участники ваших групп видят ваше имя, долю, статус оплаты и ваши сообщения в чате группы. Номер владельца группы видят её участники — чтобы перевести деньги. Оценки анонимны: участники видят только среднюю оценку человека и число оценок, а кто сколько поставил — нет. Вашу анкету в «Поиске людей» видят все пользователи SubShare: имя, рейтинг, текст анкеты, а у анкеты группы — подписку, долю новичка и свободные места. Телефон в анкетах и личных чатах не показываем. Но кто уже знает ваш номер, может написать вам в личный чат; не хотите переписываться — заблокируйте его там. Личную переписку видите только вы и ваш собеседник; если на кого-то из вас пожалуются, команда SubShare увидит текст анкеты или последние сообщения переписки — чтобы разобраться и, если нужно, удалить анкету. Остальные ваших данных не видят.",
      ],
      [
        "Друзья, которых вы добавляете",
        "Добавляя человека по номеру, вы подтверждаете, что он согласен быть в группе. Он может войти со своим номером и удалить аккаунт в любой момент.",
      ],
      [
        "Где хранятся данные",
        "На серверах хостинга Render и базы данных Neon в Германии (Франкфурт). Сообщения бота отправляются через Telegram, письма с кодами — через Gmail (Google). Деньги через SubShare не проходят, данные банковских карт мы не получаем. На сайте работает Google Analytics: он считает посещения и нажатия кнопок — без вашего имени и номера телефона, чтобы мы понимали, что улучшить. Его можно отключить блокировщиком рекламы или в настройках браузера.",
      ],
      [
        "Как удалить данные",
        "Своё сообщение в любом чате можно изменить или удалить, подержав на нём палец, а анкету — изменить или удалить на вкладке «Поиск». Профиль → «Удалить аккаунт»: профиль, ваши группы со счетами и чатами, ваше участие в чужих группах, ваши сообщения (и в личных чатах), оценки, анкеты, блокировки, жалобы и отметки об оплате приложения удаляются сразу и навсегда.",
      ],
      [
        "Связь",
        "Вопросы и просьбы — через «Написать в поддержку» в профиле (GitHub Issues). Если политика изменится, новая версия появится в приложении.",
      ],
    ],
  },
  kk: {
    title: "SubShare құпиялылық саясаты",
    intro:
      "2026 жылғы 13 желтоқсаннан бастап қолданылады. SubShare — жазылымдарды бірге төлеуді есепке алуға арналған қосымша, SubShare командасының оқу жобасы (Қазақстан). Қосымшаны пайдалана отырып, сіз деректеріңіздің төменде сипатталғандай өңделуіне келісесіз.",
    sections: [
      [
        "Қандай деректерді сақтаймыз",
        "Telegram-дағы атыңыз бен телефон нөміріңіз (кіру кезінде өзіңіз бөлісесіз) және Telegram id — немесе пошта арқылы тіркелсеңіз, атыңыз, нөміріңіз, пошта мекенжайыңыз және құпиясөзіңіз (тек оның хешін сақтаймыз — одан құпиясөзді білу мүмкін емес); таңдалған тіл; топтарыңыз, үлестеріңіз, шоттарыңыз және төлем белгілері; топ чаттарындағы хабарламалар және қатысушылардың бір-біріне қойған бағалары; «Адам іздеу» бөліміндегі хабарландыруларыңыз, жеке хабарламалар, бұғаттаулар мен шағымдар; топқа қосқан адамдардың аттары мен нөмірлері; Android қосымшасы үшін төлесеңіз — аударымның сомасы, күні және тексеру нәтижесі; SubShare туралы пікірлеріңіз.",
      ],
      [
        "Не үшін",
        "Кіру, үлестерді есептеу және шот шығару, қатысушыларға кімге және қанша аудару керегін көрсету, Telegram немесе пошта арқылы еске салу, топ қатысушылары топ чатында хат алмаса алуы және хабарландырулар мен жеке чаттар арқылы жазылымды бірге бөлісетін адам табу үшін. Жарнама жоқ, деректерді сатпаймыз.",
      ],
      [
        "Деректеріңізді кім көреді",
        "Топтарыңыздың қатысушылары атыңызды, үлесіңізді, төлем мәртебесін және топ чатындағы хабарламаларыңызды көреді. Топ иесінің нөмірін ақша аудару үшін оның қатысушылары көреді. Бағалар жасырын: қатысушылар адамның тек орташа бағасы мен бағалар санын көреді, кім қанша қойғанын көрмейді. «Адам іздеу» бөліміндегі хабарландыруыңызды SubShare-дің барлық пайдаланушылары көреді: атыңыз, рейтингіңіз, хабарландыру мәтіні, ал топ хабарландыруында — жазылым, жаңа қатысушының үлесі және бос орындар. Хабарландыруларда және жеке чаттарда телефон көрсетілмейді. Бірақ нөміріңізді білетін адам сізге жеке чатқа жаза алады; хат алмасқыңыз келмесе, оны сол жерде бұғаттаңыз. Жеке хат алмасуды тек сіз бен әңгімелесушіңіз көресіз; біреуіңізге шағым түссе, SubShare командасы мән-жайды анықтап, қажет болса хабарландыруды өшіру үшін хабарландыру мәтінін немесе соңғы хабарламаларды көреді. Басқалар деректеріңізді көрмейді.",
      ],
      [
        "Сіз қосатын достар",
        "Адамды нөмірі бойынша қосқанда, оның топта болуға келісетінін растайсыз. Ол өз нөмірімен кіріп, аккаунтын кез келген уақытта өшіре алады.",
      ],
      [
        "Деректер қайда сақталады",
        "Render хостингі мен Neon дерекқорының Германиядағы (Франкфурт) серверлерінде. Бот хабарламалары Telegram арқылы, кодтары бар хаттар Gmail (Google) арқылы жіберіледі. Ақша SubShare арқылы өтпейді, банк карталарының деректерін алмаймыз. Сайтта Google Analytics жұмыс істейді: ол кірулер мен батырма басуларды санайды — атыңыз бен телефон нөміріңізсіз, нені жақсарту керегін түсіну үшін. Оны жарнама бұғаттағышпен немесе браузер баптауларында өшіруге болады.",
      ],
      [
        "Деректерді қалай өшіруге болады",
        "Кез келген чаттағы өз хабарламаңызды оны басып тұру арқылы өзгертуге немесе өшіруге, ал хабарландыруды «Іздеу» бетінде өзгертуге немесе өшіруге болады. Профиль → «Аккаунтты өшіру»: профиль, шоттары мен чаттарымен бірге топтарыңыз, басқа топтардағы қатысуыңыз, хабарламаларыңыз (жеке чаттардағы да), бағаларыңыз, хабарландыруларыңыз, бұғаттаулар, шағымдар және қосымша төлемінің белгілері бірден және біржола өшіріледі.",
      ],
      [
        "Байланыс",
        "Сұрақтар мен өтініштер — профильдегі «Қолдау қызметіне жазу» арқылы (GitHub Issues). Саясат өзгерсе, жаңа нұсқасы қосымшада пайда болады.",
      ],
    ],
  },
  en: {
    title: "SubShare Privacy Policy",
    intro:
      "Effective December 13, 2026. SubShare is an app for tracking shared subscription payments, a student project by the SubShare team (Kazakhstan). By using the app, you agree to the processing of your data as described below.",
    sections: [
      [
        "What we store",
        "Your name and phone number from Telegram (you share them yourself when signing in) and your Telegram id — or, if you sign up with email, your name, number, email address and password (we only store its hash, which can't be turned back into the password); your chosen language; your groups, shares, bills and payment marks; messages in group chats and the ratings members give each other; your listings in “People search”, private messages, blocks and reports; names and numbers of the people you add to groups; if you pay for the Android app, the amount, date and check result of the transfer; the reviews of SubShare you leave.",
      ],
      [
        "Why",
        "To sign you in, calculate shares and create bills, show members whom to pay and how much, send reminders in Telegram or by email, let group members talk in the group chat, and help you find people to share a subscription with through listings and private chats. There are no ads, and we don't sell data.",
      ],
      [
        "Who sees your data",
        "Members of your groups see your name, share, payment status and your messages in the group chat. Group members see the owner's phone number so they can send money. Ratings are anonymous: members see only a person's average rating and the number of ratings, not who gave what. All SubShare users can see your listing in “People search”: your name, rating and listing text, and for a group listing, the subscription, a newcomer's share and free places. Phone numbers aren't shown in listings or private chats. But someone who already knows your number can message you privately; if you don't want to talk to them, block them in that chat. Only you and the other person see a private conversation; if one of you is reported, the SubShare team sees the listing text or the latest messages of the conversation to look into it and remove the listing if needed. No one else can see your data.",
      ],
      [
        "Friends you add",
        "When you add someone by phone number, you confirm that they agree to be in the group. They can sign in with their number and delete their account at any time.",
      ],
      [
        "Where data is stored",
        "On Render hosting and Neon database servers in Germany (Frankfurt). Bot messages are sent via Telegram, and emails with codes via Gmail (Google). Money doesn't go through SubShare, and we never receive bank card details. The website uses Google Analytics: it counts visits and button clicks — without your name or phone number — so we know what to improve. You can turn it off with an ad blocker or in your browser settings.",
      ],
      [
        "How to delete your data",
        "To edit or delete your message in any chat, press and hold it; to edit or delete a listing, use the “Search” tab. Profile → “Delete account”: your profile, your groups with their bills and chats, your membership in other groups, and your messages (including private chats), ratings, listings, blocks, reports and app payment records are deleted immediately and permanently.",
      ],
      [
        "Contact",
        "Questions and requests — via “Contact support” in your profile (GitHub Issues). If this policy changes, the new version will appear in the app.",
      ],
    ],
  },
};

export default function PrivacyScreen() {
  return <Document doc={TEXT[getLanguage()]} />;
}
