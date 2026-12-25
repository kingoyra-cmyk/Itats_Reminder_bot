from cloud_bot import Endpoint
import hashlib
import os
import database


class handler(Endpoint):
    def do_GET(self):
        secret = os.getenv("WEBHOOK_SECRET")
        if not secret or not os.getenv("REMINDER_DATABASE_URL"):
            return self.send_error(503)
        database.init_db()
        self.send_response(200)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(hashlib.sha256(secret.encode()).hexdigest().encode())
