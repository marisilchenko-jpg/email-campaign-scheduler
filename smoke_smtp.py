import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

from aiosmtpd.controller import Controller
from cryptography.fernet import Fernet

with tempfile.TemporaryDirectory() as d:
    os.environ.update(
        DB=d + "/db",
        SMTP_KEY=Fernet.generate_key().decode(),
        PUBLIC_URL="http://localhost:8080",
        SMTP_MAX_EMAILS_PER_HOUR="5000",
    )
    import engine as e

    received = []

    class Sink:
        async def handle_DATA(self, server, session, envelope):
            received.append(time.time())
            return "250 ok"

    server = Controller(Sink(), hostname="127.0.0.1", port=18026)
    server.start()
    e.migrate()
    due = time.time() + 3
    with e.db(True) as c:
        e.save_config(c, dict(e.config(c), host="127.0.0.1", port=18026, mode="NONE"))
        c.executescript(
            """INSERT INTO lists VALUES(1,'A');INSERT INTO campaigns(id,subject,sender,address,html,targets) VALUES(1,'Hello','Mail','me@example.com','Hi','[1]');"""
        )
        e.ingest(c, 1, [("test@example.com", "", "")])
        e.launch(
            c, 1, datetime.fromtimestamp(due, timezone.utc).isoformat(), time.time(), 1
        )
    w = subprocess.Popen([sys.executable, "engine.py"])
    try:
        time.sleep(7)
        with e.db() as c:
            assert c.execute("SELECT state FROM campaigns").fetchone()[0] == "COMPLETED"
        assert len(received) == 1 and received[0] >= due
        print("OK", received[0] - due)
    finally:
        w.terminate()
        w.wait()
        server.stop()
