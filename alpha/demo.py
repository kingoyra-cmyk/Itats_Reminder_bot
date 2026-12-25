from cryptography.fernet import Fernet
from v2.core import Bot, Expired
import time


def link(bot, tg, wa):
    code = bot.command("tg", tg, "/hubungkanwa").split()[-1]
    answer = bot.command("wa", wa, "/taut " + code).split()[-1]
    assert bot.command("tg", tg, "/konfirmasiwa " + answer) == "WhatsApp terhubung."
    bot.command("tg", tg, "/ikut")
    return bot.q("SELECT id FROM users WHERE tg=?", (tg,)).fetchone()[0]


if __name__ == "__main__":
    now = int(time.time())
    bot = Bot(":memory:", Fernet.generate_key(), "admin")
    for name in ("Aryo", "Jingga"):
        uid = link(bot, name, name + "-WA")
        bot.connect(uid, "simulasi-" + name)

    def fetch(uid, secret):
        return [
            dict(
                id="BD7",
                name="Basis Data · Praktikum 7",
                due=now + 7200,
                submitted=uid == 2,
            )
        ]

    bot.poll(fetch, now)
    bot.drain(print, now)
    draft = bot.command("tg", "admin", "/broadcast Jadwal praktikum berubah.")
    print(draft)
    print(bot.command("tg", "admin", draft.splitlines()[-1]))
    bot.drain(print, now)
