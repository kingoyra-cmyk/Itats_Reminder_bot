import json, os, queue, subprocess, threading, time, secrets
from pathlib import Path
from urllib.request import Request, urlopen
from cryptography.fernet import Fernet
from .core import Bot


class WhatsApp:
    def __init__(self, inbox):
        self.ready = False
        self.inbox = inbox
        self.acks = queue.Queue()
        self.proc = subprocess.Popen(
            ["node", "bridge.mjs"],
            **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf8",
        )
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        for line in self.proc.stdout:
            try:
                data = json.loads(line)
                if "ready" in data:
                    self.ready = data["ready"]
                elif "ack" in data:
                    self.acks.put((data["ack"], data["ok"]))
                else:
                    self.inbox.put(("wa", data["addr"], data["text"], data["id"]))
            except (ValueError, KeyError, TypeError):
                continue
        self.ready = False

    def send(self, addr, text):
        if not self.ready:
            raise ConnectionError()
        key = secrets.token_hex(10)
        self.proc.stdin.write(json.dumps(dict(addr=addr, text=text, id=key)) + "\n")
        self.proc.stdin.flush()
        while True:
            k, ok = self.acks.get(timeout=20)
            if k == key:
                if not ok:
                    raise ConnectionError()
                return


def telegram(method, **args):
    req = Request(
        "https://api.telegram.org/bot" + os.environ["TG_TOKEN"] + "/" + method,
        json.dumps(args).encode(),
        {"Content-Type": "application/json"},
    )
    with urlopen(req, timeout=25) as r:
        return json.load(r)["result"]


def listen(inbox):
    global last_tg
    offset = None
    while True:
        try:
            events = telegram(
                "getUpdates", offset=offset, timeout=10, allowed_updates=["message"]
            )
            last_tg = time.time()
            for event in events:
                msg = event.get("message", {})
                if (
                    msg.get("chat", {}).get("type") == "private"
                    and "text" in msg
                    and msg["chat"]["id"] == msg["from"]["id"]
                ):
                    inbox.put(
                        (
                            "tg",
                            str(msg["chat"]["id"]),
                            msg["text"],
                            str(event["update_id"]),
                        )
                    )
                offset = event["update_id"] + 1
        except Exception as error:
            print("Telegram tertunda", type(error).__name__)
            time.sleep(10)


last_tg = 0


def main(fetch=None):
    os.umask(0o077)
    Path("data").mkdir(exist_ok=True)
    if not os.getenv("TG_TOKEN"):
        raise SystemExit("Tetapkan TG_TOKEN bot uji dahulu.")
    bot = Bot("data/v2.db", os.environ["REMINDER_KEY"].encode(), os.getenv("ADMIN_TG"))
    inbox = queue.Queue()
    wa = WhatsApp(inbox) if os.getenv("ENABLE_WA") == "1" else None
    threading.Thread(target=listen, args=(inbox,), daemon=True).start()

    def send(ch, addr, text):
        if ch == "tg":
            telegram("sendMessage", chat_id=addr, text=text)
        elif wa:
            wa.send(addr, text)
        else:
            raise ConnectionError()

    check = 0
    while True:
        try:
            ch, addr, text, key = inbox.get(timeout=1)
            ident = json.dumps([ch, addr, key])
            if not bot.q("SELECT 1 FROM seen WHERE k=?", (ident,)).fetchone():
                reply = bot.command(ch, addr, text)
                with bot.db:
                    bot.q("INSERT INTO seen VALUES(?)", (ident,))
                try:
                    send(ch, addr, reply)
                except Exception as error:
                    print("Balasan gagal", ch, type(error).__name__)
        except queue.Empty:
            pass
        now = time.time()
        if now >= check:
            with bot.db:
                bot.db.executemany("INSERT OR REPLACE INTO admin_config VALUES(?,?)",
                    [("pulse",str(now)),("wa",str(int(bool(wa and wa.ready)))),("tg",str(last_tg))])
            if fetch:
                bot.poll(fetch, now)
            bot.reminders(now)
            check = now + 10
        if wa and wa.proc.poll() is not None:
            raise SystemExit("Bridge Wa berhenti. Periksa instalasi Node dan sesi.")
        bot.drain(send, now, 5, wa_ready=bool(wa and wa.ready))


if __name__ == "__main__":
    main()
