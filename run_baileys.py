"""Entry point for the combined Telegram and WhatsApp worker."""
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
ALPHA = ROOT / "alpha"
sys.path.insert(0, str(ALPHA))


def main():
    load_dotenv(ROOT / ".env")
    if not os.getenv("TG_TOKEN") or not os.getenv("REMINDER_KEY"):
        raise SystemExit("Isi TG_TOKEN dan REMINDER_KEY khusus worker v2.")
    if os.getenv("TG_TOKEN") == os.getenv("TELEGRAM_BOT_TOKEN"):
        raise SystemExit("Token v2 sama dengan bot Vercel. Gunakan bot uji terpisah.")
    os.environ.setdefault("ENABLE_WA", "1")
    os.chdir(ALPHA)
    from v2.run import main as run
    from whatsapp import fetch
    run(fetch)


if __name__ == "__main__":
    main()
