"""A text to send people before their voice goes on the site, in English and Russian. Plain words, not legal advice."""

import itertools
import shutil
from pathlib import Path

ENGLISH = """\
Can I put your recordings on a private page?

We record every microphone on its own. I would like to put your part on a private page for you, so that you can hear yourself
and see which notes to work on.

What is on it
- Your own microphone or instrument, song by song. Your microphone also picks up a little of whoever stands next to you, and a little
  of you is on theirs.
- A dot for every long note. A computer measured it, and it makes mistakes.
- For some notes that were off, the same note in tune. The computer makes it from your own voice. It is never you singing, and the page
  says so.

Who can hear it
- You, with a link of your own. Anyone you pass the link on to can open it too.
- The leaders of the group. They hear everyone, and everyone together.
- Nobody else. Other singers don't get your page. If I ever want to put your voice into a practice mix for the others, I will ask you again.

Where it is
- {where}
- {until}

You can say no, now or later, and you don't have to say why. It changes nothing about your place in the group. Tell me, and I take your
recordings off the page.

If you are under 18, please ask a parent to answer too.

To say yes, answer with: Yes, you can put my recordings on "{title}".
"""
RUSSIAN = """\
Можно ли выложить ваши записи на закрытую страницу?

Мы записываем каждый микрофон отдельно. Я хочу выложить вашу партию на закрытую страницу для вас, чтобы вы могли
послушать себя и увидеть, над какими нотами поработать.

Что там будет
- Ваш микрофон или инструмент, песня за песней. Ваш микрофон немного слышит того, кто стоит рядом, а его микрофон немного слышит вас.
- Точка на каждую долгую ноту. Её измерил компьютер, и он ошибается.
- Для некоторых неточных нот та же нота, но чисто. Компьютер делает её из вашего голоса. Так вы не пели, и на странице это написано.

Кто это услышит
- Вы, по своей личной ссылке. Если вы передадите ссылку, её сможет открыть и другой человек.
- Руководители группы. Они слышат каждого отдельно и всех вместе.
- Больше никто. Другие певцы вашу страницу не получат. Если понадобится добавить ваш голос в запись для репетиций других, я спрошу ещё раз.

Где это хранится
- {where}
- {until}

Можно отказаться, сейчас или потом, и не объяснять почему. На ваше место в группе это не влияет. Скажите мне, и я уберу ваши записи.

Если вам нет 18 лет, пусть ответит и кто-то из родителей.

Если вы согласны, ответьте так: «Да, мои записи можно выложить на страницу "{title}"».
"""


def _days_ru(n):
    return "день" if n % 10 == 1 and n % 100 != 11 else "дня" if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else "дней"


def texts(title, days=None):
    """{language: text}. days: how long a service stays on the site, None when nothing is ever deleted by itself"""
    return {
        "English": ENGLISH.format(
            title=title,
            where="On my computer, and on the internet in an account of my own. Search engines are asked to stay away.",
            until=f"Each service is taken off {days} days after it was added. I keep the recording itself on my computer."
            if days else "It stays there until I take it off. Ask me at any time and I will.",
        ),
        "Russian": RUSSIAN.format(
            title=title,
            where="На моём компьютере и в интернете, в моей собственной учётной записи. Поисковикам запрещено её показывать.",
            until=f"Каждое служение убирается через {days} {_days_ru(days)} после того, как его выложили. Сама запись остаётся на моём компьютере."
            if days else "Пока я это не уберу. Попросите в любое время, и я уберу.",
        ),
    }


def write(folder, title, days=None):
    """the leader may have changed the words, so a file that says something else is kept under another name"""
    out, kept = [], []
    for language, text in texts(title, days).items():
        f = Path(folder) / f"Ask first, {language}.txt"
        if f.is_file() and f.read_text(encoding="utf-8-sig", errors="replace") != text:
            names = (f"{f.name}.before{f' {n}' if n > 1 else ''}" for n in itertools.count(1))
            kept.append(next(q for q in map(f.with_name, names) if not q.exists()))
            shutil.copyfile(f, kept[-1])
        f.write_text(text, encoding="utf-8")
        out.append(f)
    if kept:
        print(f"What you had before, with any words you changed, is kept as {' and '.join(q.name for q in kept)}.")
    return out
