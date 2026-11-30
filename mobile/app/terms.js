// Условия использования на трёх языках. Ссылки на них — на экране входа и в профиле.
// Меняете текст — поменяйте его во всех трёх языках и обновите дату.
import { Document } from "../components/Document";
import { getLanguage } from "../lib/i18n";

const TEXT = {
  ru: {
    title: "Условия использования SubShare",
    intro: "Действуют с 1 декабря 2026 года. Входя в SubShare, вы принимаете эти условия.",
    sections: [
      [
        "Что такое SubShare",
        "Приложение помогает делить стоимость подписки между участниками группы: считает доли, выставляет счета и напоминает об оплате. Веб-версия SubShare бесплатна, а приложение для Android — платное (см. ниже).",
      ],
      [
        "Деньги",
        "Деньги через SubShare не проходят: участники сами переводят свою долю владельцу группы (например, через Kaspi), а в приложении это только отмечается. SubShare не отвечает за переводы между участниками.",
      ],
      [
        "Оплата приложения для Android",
        "Приложение для Android платное: цена за 30 дней указана на сайте перед скачиванием. Оплата — переводом команде SubShare по номеру телефона (Kaspi или любой банк); номер тоже показан на сайте. Команда проверяет переводы вручную; если перевод не нашёлся, оплаченные дни не засчитываются. Веб-версия бесплатна. Тем, кто зарегистрировался до появления оплаты, приложение бесплатно.",
      ],
      [
        "Сервисы подписок",
        "SubShare не продаёт аккаунты и не связан с Netflix, Spotify, YouTube, Яндексом и другими сервисами; их названия принадлежат их владельцам. Соблюдайте правила сервиса о том, с кем можно делиться подпиской.",
      ],
      [
        "Ваши обязанности",
        "Указывайте верные данные, добавляйте в группы только тех, кто согласен, и не используйте SubShare, чтобы обманывать других людей. В чатах не оскорбляйте людей и не присылайте рекламу, а оценки ставьте честно. Владелец группы может удалять сообщения в её чате.",
      ],
      [
        "Поиск людей",
        "В «Поиске людей» можно разместить анкету — «ищу участников» для своей группы или «ищу группу» — и переписываться с авторами анкет в личном чате. SubShare только знакомит людей и не проверяет их: не переводите деньги, пока не вступили в группу и не убедились, что подписка работает. Не размещайте в анкетах рекламу, чужие данные и предложения продать аккаунт. Помните, что многие семейные тарифы разрешают делиться подпиской только с теми, кто живёт с вами. Неприятного собеседника можно заблокировать, а на анкету или переписку — пожаловаться: команда SubShare проверит жалобу и может удалить анкету.",
      ],
      [
        "«Как есть»",
        "SubShare — учебный проект: приложение предоставляется «как есть», возможны ошибки и перерывы в работе. Мы стараемся быстро их исправлять.",
      ],
      [
        "Удаление аккаунта",
        "Вы можете в любой момент удалить аккаунт в профиле. Мы можем заблокировать аккаунт, если им пользуются для обмана.",
      ],
      ["Связь", "Вопросы — через «Написать в поддержку» в профиле."],
    ],
  },
  kk: {
    title: "SubShare пайдалану шарттары",
    intro:
      "2026 жылғы 1 желтоқсаннан бастап қолданылады. SubShare-ге кіре отырып, сіз осы шарттарды қабылдайсыз.",
    sections: [
      [
        "SubShare деген не",
        "Қосымша жазылым құнын топ қатысушылары арасында бөлуге көмектеседі: үлестерді есептейді, шот шығарады және төлем туралы еске салады. SubShare веб-нұсқасы тегін, ал Android қосымшасы ақылы (төменде қараңыз).",
      ],
      [
        "Ақша",
        "Ақша SubShare арқылы өтпейді: қатысушылар өз үлесін топ иесіне өздері аударады (мысалы, Kaspi арқылы), ал қосымшада бұл тек белгіленеді. SubShare қатысушылар арасындағы аударымдарға жауап бермейді.",
      ],
      [
        "Android қосымшасының төлемі",
        "Android қосымшасы ақылы: 30 күндік бағасы жүктеу алдында сайтта көрсетілген. Төлем — SubShare командасына телефон нөмірі бойынша аударым (Kaspi немесе кез келген банк); нөмір де сайтта көрсетілген. Команда аударымдарды қолмен тексереді; аударым табылмаса, төленген күндер есептелмейді. Веб-нұсқа тегін. Төлем енгізілгенге дейін тіркелгендер үшін қосымша тегін.",
      ],
      [
        "Жазылым сервистері",
        "SubShare аккаунт сатпайды және Netflix, Spotify, YouTube, Яндекс және басқа сервистермен байланысты емес; олардың атаулары иелеріне тиесілі. Жазылыммен кіммен бөлісуге болатыны туралы сервис ережелерін сақтаңыз.",
      ],
      [
        "Сіздің міндеттеріңіз",
        "Дұрыс деректерді көрсетіңіз, топқа тек келісетін адамдарды қосыңыз және SubShare-ді басқаларды алдау үшін пайдаланбаңыз. Чаттарда адамдарды қорламаңыз және жарнама жібермеңіз, ал бағаларды әділ қойыңыз. Топ иесі оның чатындағы хабарламаларды өшіре алады.",
      ],
      [
        "Адам іздеу",
        "«Адам іздеу» бөлімінде хабарландыру жариялауға болады — өз тобыңызға «қатысушы іздеймін» немесе «топ іздеймін» — және хабарландыру авторларымен жеке чатта хат алмасуға болады. SubShare адамдарды тек таныстырады және оларды тексермейді: топқа қосылып, жазылымның жұмыс істейтініне көз жеткізбейінше ақша аудармаңыз. Хабарландыруларда жарнама, бөтен адамдардың деректерін және аккаунт сату туралы ұсыныстарды жарияламаңыз. Көптеген отбасылық тарифтер жазылыммен тек бірге тұратын адамдармен бөлісуге рұқсат ететінін ұмытпаңыз. Жағымсыз әңгімелесушіні бұғаттауға, ал хабарландыруға немесе хат алмасуға шағымдануға болады: SubShare командасы шағымды тексеріп, хабарландыруды өшіруі мүмкін.",
      ],
      [
        "«Қалай бар болса, солай»",
        "SubShare — оқу жобасы: қосымша «қалай бар болса, солай» ұсынылады, қателер мен үзілістер болуы мүмкін. Біз оларды тез түзетуге тырысамыз.",
      ],
      [
        "Аккаунтты өшіру",
        "Аккаунтты профильде кез келген уақытта өшіре аласыз. Аккаунт алдау үшін пайдаланылса, оны бұғаттауымыз мүмкін.",
      ],
      ["Байланыс", "Сұрақтар — профильдегі «Қолдау қызметіне жазу» арқылы."],
    ],
  },
  en: {
    title: "SubShare Terms of Use",
    intro: "Effective December 1, 2026. By signing in to SubShare, you accept these terms.",
    sections: [
      [
        "What SubShare is",
        "The app helps split the cost of a subscription among group members: it calculates shares, creates bills and reminds about payments. The SubShare web version is free; the Android app is paid (see below).",
      ],
      [
        "Money",
        "Money doesn't go through SubShare: members send their share to the group owner themselves (for example, via Kaspi), and the app only records it. SubShare isn't responsible for transfers between members.",
      ],
      [
        "Paying for the Android app",
        "The Android app is paid: the price for 30 days is shown on the website before you download it. You pay by a transfer to the SubShare team by phone number (Kaspi or any bank); the number is shown on the website too. The team checks transfers by hand; if a transfer isn't found, the paid days don't count. The web version is free. For people who signed up before payment was introduced, the app is free.",
      ],
      [
        "Subscription services",
        "SubShare doesn't sell accounts and isn't affiliated with Netflix, Spotify, YouTube, Yandex or other services; their names belong to their owners. Follow each service's rules about whom you may share a subscription with.",
      ],
      [
        "Your responsibilities",
        "Provide accurate information, add only people who agree to be in a group, and don't use SubShare to deceive others. Don't insult people or send ads in chats, and rate others fairly. A group owner can delete messages in the group's chat.",
      ],
      [
        "People search",
        "In “People search” you can post a listing — “looking for members” for your group or “looking for a group” — and talk to listing authors in a private chat. SubShare only introduces people and doesn't verify them: don't send money until you have joined the group and made sure the subscription works. Don't post ads, other people's data or offers to sell accounts in listings. Remember that many family plans only allow sharing with people who live with you. You can block an unpleasant person and report a listing or conversation: the SubShare team will review the report and may remove the listing.",
      ],
      [
        "“As is”",
        "SubShare is a student project provided “as is”; errors and interruptions are possible. We try to fix them quickly.",
      ],
      [
        "Deleting your account",
        "You can delete your account in your profile at any time. We may block an account that is used for fraud.",
      ],
      ["Contact", "Questions — via “Contact support” in your profile."],
    ],
  },
};

export default function TermsScreen() {
  return <Document doc={TEXT[getLanguage()]} />;
}
