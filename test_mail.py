import io
import os
import re
import smtplib
import sqlite3
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from unittest.mock import patch

from cryptography.fernet import Fernet

tmp = tempfile.TemporaryDirectory()
os.environ.update(
    DB=tmp.name + "/db",
    PUBLIC_URL="http://localhost:8080",
    SECRET_KEY="a" * 40,
    ADMIN_PASSWORD="a" * 20,
    SMTP_KEY=Fernet.generate_key().decode(),
    SMTP_MAX_EMAILS_PER_HOUR="5000",
)
import engine as e
from app import app


def iso(t):
    return datetime.fromtimestamp(t, UTC).isoformat()


class Test(unittest.TestCase):
    def setUp(self):
        e.DB = tmp.name + "/" + e.token()
        e.migrate()
        with e.db(True) as c:
            c.executescript("""INSERT INTO lists VALUES(1,'A'),(2,'B');
        INSERT INTO campaigns(id,name,subject,sender,address,source,html,targets,created) VALUES(1,'A','Hi','Demo','demo@example.com','Hi','Hi {{firstName}}','[1,2]',0);""")
            e.ingest(c, 1, [("A@example.com", "Анна", "")])
            e.ingest(c, 2, [("a@example.com", "", "")])
            e.save_config(
                c, dict(e.config(c), host="127.0.0.1", port=18025, mode="NONE")
            )

    def row(self, sql="select * from jobs"):
        with e.db() as c:
            return c.execute(sql).fetchone()

    def start(self, t=""):
        with e.db(True) as c:
            e.launch(c, 1, t, 100, 1)

    def test_csv(self):
        for sep in ",;\t":
            self.assertEqual(
                e.parse_csv("email" + sep + "имя\na@example.com" + sep + '"А, Б"')[0][
                    1
                ][1],
                "А, Б",
            )

    def test_unique(self):
        self.start()
        self.assertEqual(self.row()["email"], "a@example.com")
        self.assertEqual(self.row("select count(*) from jobs")[0], 1)
        with self.assertRaises(ValueError):
            self.start()
        with self.assertRaises(sqlite3.IntegrityError), e.db(True) as c:
            c.execute('insert into jobs(cid,email) values(1,"a@example.com")')

    def test_past(self):
        with self.assertRaises(ValueError):
            self.start(iso(99))
        self.assertEqual(
            e.future("2030-01-02T03:00:00+02:00", 100),
            e.future("2030-01-02T01:00:00Z", 100),
        )

    def test_schedule_restart(self):
        self.start(iso(200))
        self.assertEqual(self.row("select state from campaigns")[0], "SCHEDULED")
        self.assertIsNone(e.claim(199))
        e.migrate()
        self.assertTrue(e.claim(230))
        self.assertIsNone(e.claim(231))
        self.assertIsNone(e.claim(840))
        self.assertEqual(self.row()["status"], "FAILED")

    def test_move(self):
        self.start(iso(200))
        with e.db(True) as c:
            e.change(c, 1, "move", 101, iso(300))
        self.assertIsNone(e.claim(200))
        self.assertTrue(e.claim(300))
        with self.assertRaises(ValueError), e.db(True) as c:
            e.change(c, 1, "move", 301, iso(400))

    def test_cancel(self):
        self.start(iso(200))
        with e.db(True) as c:
            e.change(c, 1, "cancel", 105)
        self.assertIsNone(e.claim(400))
        self.assertEqual(self.row()["status"], "CANCELLED")

    def test_pause_resume(self):
        self.start()
        with e.db(True) as c:
            e.change(c, 1, "pause", 101)
        self.assertIsNone(e.claim(110))
        with e.db(True) as c:
            e.change(c, 1, "resume", 112)
        self.assertTrue(e.claim(113))

    def test_concurrent(self):
        self.start(iso(120))
        with ThreadPoolExecutor(5) as pool:
            self.assertEqual(sum(bool(x) for x in pool.map(e.claim, [125] * 5)), 1)

    def test_rate(self):
        self.start(iso(200))
        with e.db(True) as c:
            c.executemany("insert into slots values(?)", [(150,)] * 5000)
        self.assertIsNone(e.claim(3749))
        self.assertTrue(e.claim(3750))

    def test_retry(self):
        self.start()
        with patch.object(
            e, "deliver", side_effect=smtplib.SMTPDataError(451, b"private")
        ):
            for n in range(3):
                e.tick()
                self.assertEqual(self.row()["status"], "FAILED" if n == 2 else "QUEUED")
                with e.db(True) as c:
                    c.execute("update jobs set ready=0")
        self.assertEqual(self.row()["error"], "SMTP 451")

    def test_unsub(self):
        self.start()
        app.test_client().post("/unsubscribe/" + self.row()["unsub"])
        with patch.object(e, "deliver") as fn:
            e.tick()
            fn.assert_not_called()
        self.assertEqual(self.row()["status"], "SKIPPED")

    def test_mail(self):
        from aiosmtpd.controller import Controller

        received = []

        class Sink:
            async def handle_DATA(self, server, session, envelope):
                received.append(envelope)
                return "250 ok"

        server = Controller(Sink(), hostname="127.0.0.1", port=18025)
        server.start()
        try:
            self.start()
            e.tick()
            e.tick()
            self.assertEqual(len(received), 1)
            self.assertEqual(self.row()["status"], "SENT")
            self.assertEqual(self.row("select state from campaigns")[0], "COMPLETED")
        finally:
            server.stop()
        for _ in range(2):
            app.test_client().get("/open/" + self.row()["pixel"])
        self.assertEqual(
            tuple(self.row("select sum(opens),count(firstOpen) from jobs")), (2, 1)
        )

    def test_personalize(self):
        self.assertEqual(
            e.personalize(
                "{{firstName}} {{lastName}}", dict(firstName="<b>", lastName=None)
            ),
            "&lt;b&gt; ",
        )
        self.assertNotIn("script", e.clean("<script>alert(1)</script><b>x</b>"))

    def test_web(self):
        app.testing = True
        client = app.test_client()
        self.assertEqual(client.get("/contacts").status_code, 302)
        self.assertEqual(client.post("/do/launch").status_code, 403)
        client.get("/login")

        def post(url, **data):
            with client.session_transaction() as s:
                data["csrf"] = s["csrf"]
            return client.post(url, data=data, follow_redirects=True)

        post("/login", password="a" * 20)
        for path in [
            "/",
            "/contacts",
            "/lists",
            "/settings",
            "/compose",
            "/campaigns",
            "/detail?id=1",
        ]:
            self.assertEqual(client.get(path).status_code, 200)
        post(
            "/do/import",
            lid="1",
            file=(io.BytesIO(b"email,name\nb@example.com,B"), "sample.csv"),
        )
        post("/do/map", lid="1", sep="comma", col=["email", "firstName"], header="on")
        r = post(
            "/do/draft",
            name="Test",
            subject="Hi",
            address="me@example.com",
            sender="Me",
            source="<b>Hi</b>",
            lists="1",
        )
        digest = re.search(b'name=digest value="(.*?)"', r.data)[1].decode()
        r = post(
            "/do/launch",
            id="2",
            mode="later",
            when=iso(time.time() + 600),
            digest=digest,
        )
        self.assertIn(b"SCHEDULED", r.data)
        self.assertEqual(self.row("select count(*) from jobs")[0], 2)

    def test_immediate_and_test_email(self):
        client = app.test_client()
        with client.session_transaction() as s:
            s.update(admin=True, csrf="ok")
        with patch.object(e, "deliver") as fn:
            r = client.post(
                "/do/test", data=dict(id=1, recipient="demo@example.com", csrf="ok")
            )
            self.assertEqual(r.status_code, 302)
            fn.assert_called_once()
            self.assertIsNone(self.row())
        from app import audience_hash

        with e.db() as c:
            digest = audience_hash(e.audience(c, "[1,2]")[0])
        data = dict(id=1, mode="now", digest=digest, csrf="ok")
        self.assertEqual(client.post("/do/launch", data=data).status_code, 302)
        self.assertEqual(client.post("/do/launch", data=data).status_code, 400)
        self.assertTrue(e.claim(time.time()))
