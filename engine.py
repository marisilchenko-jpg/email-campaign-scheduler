import csv
import html
import io
import json
import os
import re
import secrets
import smtplib
import sqlite3
import ssl
import time
from contextlib import closing, contextmanager
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path

import nh3
from cryptography.fernet import Fernet
from dotenv import load_dotenv
from email_validator import EmailNotValidError, validate_email

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
DB = os.getenv("DB", "data/mail.db")
BASE = os.getenv("PUBLIC_URL", "http://localhost:8080").rstrip("/")
LIMIT = int(os.getenv("SMTP_MAX_EMAILS_PER_HOUR", "5000"))
if LIMIT < 1:
    raise ValueError("Некорректный лимит")


def token():
    return secrets.token_urlsafe(32)


@contextmanager
def db(write=False):
    with closing(sqlite3.connect(DB, timeout=15)) as c:
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        with c:
            if write:
                c.execute("BEGIN IMMEDIATE")
            yield c


def migrate():
    Path(DB).parent.mkdir(exist_ok=True, parents=True)
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        if c.execute("PRAGMA user_version").fetchone()[0] == 0:
            c.executescript((ROOT / "001.sql").read_text(encoding="utf8"))


def config(c):
    row = c.execute("SELECT config FROM smtp").fetchone()
    if row:
        return json.loads(Fernet(os.environ["SMTP_KEY"]).decrypt(row[0]))
    return dict(
        host="smtp-pulse.com",
        port=587,
        mode="STARTTLS",
        sender="",
        address="",
        reply="",
        username="",
        password="",
    )


def save_config(c, data):
    secret = Fernet(os.environ["SMTP_KEY"]).encrypt(json.dumps(data).encode())
    c.execute("REPLACE INTO smtp VALUES(1,?)", (secret,))


def address(s):
    try:
        return validate_email(
            s.strip(), check_deliverability=False, allow_smtputf8=False
        ).normalized.lower()
    except EmailNotValidError:
        raise ValueError("Проверьте адрес электронной почты") from None


def parse_csv(data, sep=None):
    if not sep:
        try:
            sep = csv.Sniffer().sniff(data[:4096], delimiters=",;\t").delimiter
        except csv.Error:
            sep = max(",;\t", key=data.splitlines()[0].count)
    return list(csv.reader(io.StringIO(data), delimiter=sep, strict=True)), sep


def ingest(c, lid, rows):
    counts = [0] * 4
    for raw, first, last in rows:
        if not raw.strip():
            counts[3] += 1
            continue
        try:
            e = address(raw)
        except ValueError:
            counts[2] += 1
            continue
        if c.execute("SELECT 1 FROM blocked WHERE email=?", (e,)).fetchone():
            counts[3] += 1
            continue
        c.execute(
            "INSERT OR IGNORE INTO contacts VALUES(?,?,?)", (e, first[:100], last[:100])
        )
        counts[
            1
            - c.execute("INSERT OR IGNORE INTO members VALUES(?,?)", (lid, e)).rowcount
        ] += 1
    return counts


def clean(s):
    return nh3.clean(
        s,
        tags=set(
            [
                "p",
                "div",
                "span",
                "br",
                "h1",
                "h2",
                "h3",
                "b",
                "i",
                "u",
                "strong",
                "em",
                "a",
                "ul",
                "ol",
                "li",
            ]
        ),
        attributes={"a": {"href"}, "*": {"align", "style"}},
        filter_style_properties={"text-align"},
        url_schemes={"https", "http", "mailto"},
    )


def personalize(s, j, escape=True):
    return re.sub(
        r"\{\{(firstName|lastName|email)\}\}",
        lambda m: html.escape(j[m[1]] or "") if escape else j[m[1]] or "",
        s,
    )


def audience(c, targets):
    rows = c.execute(
        """SELECT contacts.*,count(*) n,blocked.reason FROM members
    JOIN contacts USING(email) LEFT JOIN blocked USING(email)
    WHERE lid IN (SELECT value FROM json_each(?)) GROUP BY email""",
        (targets,),
    ).fetchall()
    return [r for r in rows if not r["reason"]], sum(r["n"] for r in rows), len(rows)


def future(value, now):
    d = datetime.fromisoformat(value)
    if not d.tzinfo or d.timestamp() <= now:
        raise ValueError("Выберите будущее время")
    return d.timestamp()


def launch(c, cid, when, now, expected):
    a = c.execute(
        "SELECT * FROM campaigns WHERE id=? AND state='DRAFT'", (cid,)
    ).fetchone()
    if not a:
        raise ValueError("Кампания уже обработана")
    date = future(when, now) if when else None
    people = audience(c, a["targets"])[0]
    if not people or len(people) != expected:
        raise ValueError("Проверьте получателей заново")
    c.executemany(
        "INSERT INTO jobs(cid,email,firstName,lastName,pixel,unsub) VALUES(?,?,?,?,?,?)",
        (
            (cid, p["email"], p["firstName"], p["lastName"], token(), token())
            for p in people
        ),
    )
    c.execute(
        "UPDATE campaigns SET state=?,scheduledAt=? WHERE id=?",
        ("SCHEDULED" if date else "QUEUED", date, cid),
    )


def change(c, cid, op, now, value=""):
    allowed = {
        "pause": ("PAUSED", ("QUEUED", "SENDING")),
        "resume": ("QUEUED", ("PAUSED",)),
        "cancel": ("CANCELLED", ("SCHEDULED", "PAUSED", "SENDING", "QUEUED")),
        "move": ("SCHEDULED", ("SCHEDULED",)),
    }
    state, old = allowed[op]
    if not c.execute(
        "UPDATE campaigns SET state=? WHERE id=? AND state IN (SELECT value FROM json_each(?))",
        (state, cid, json.dumps(old)),
    ).rowcount:
        raise ValueError("Статус изменился, обновите страницу")
    if op == "move":
        c.execute(
            "UPDATE campaigns SET scheduledAt=? WHERE id=?", (future(value, now), cid)
        )
    if op == "cancel":
        c.execute(
            "UPDATE jobs SET status='CANCELLED' WHERE cid=? AND status='QUEUED'", (cid,)
        )


def reserve(c, now):
    c.execute("DELETE FROM slots WHERE t<=?", (now - 3600,))
    if c.execute("SELECT count(*) FROM slots").fetchone()[0] >= LIMIT:
        return False
    c.execute("INSERT INTO slots VALUES(?)", (now,))
    return True


def claim(now):
    with db(True) as c:
        c.execute(
            "UPDATE campaigns SET state='QUEUED' WHERE state='SCHEDULED' AND scheduledAt<=?",
            (now,),
        )
        # Unknown acceptance after a crash must not trigger automatic resending.
        c.execute(
            """UPDATE jobs SET status='FAILED',error='Неясный результат SMTP' WHERE status='SENDING' AND claimed<?""",
            (now - 600,),
        )
        c.execute(
            """UPDATE campaigns SET state='COMPLETED',completed=? WHERE state IN ('QUEUED','SENDING')
        AND NOT EXISTS(SELECT 1 FROM jobs WHERE cid=campaigns.id AND status IN ('QUEUED','SENDING'))""",
            (now,),
        )
        j = c.execute(
            """SELECT j.* FROM jobs j JOIN campaigns a ON a.id=j.cid WHERE
        j.status='QUEUED' AND j.ready<=? AND a.state IN ('QUEUED','SENDING') ORDER BY j.ready,j.id LIMIT 1""",
            (now,),
        ).fetchone()
        if not j:
            return None
        if c.execute("SELECT 1 FROM blocked WHERE email=?", (j["email"],)).fetchone():
            c.execute("UPDATE jobs SET status='SKIPPED' WHERE id=?", (j["id"],))
            return False
        if not reserve(c, now):
            return None
        c.execute(
            "UPDATE jobs SET status='SENDING',tries=tries+1,claimed=? WHERE id=?",
            (now, j["id"]),
        )
        c.execute(
            "UPDATE campaigns SET state='SENDING',started=coalesce(started,?) WHERE id=?",
            (now, j["cid"]),
        )
        return (
            j,
            c.execute("SELECT * FROM campaigns WHERE id=?", (j["cid"],)).fetchone(),
            config(c),
        )


def message(a, j, test=False):
    m = EmailMessage()
    m["From"] = formataddr((a["sender"], a["address"]))
    m["To"] = j["email"]
    if a["reply"]:
        m["Reply-To"] = a["reply"]
    m["Subject"] = (
        personalize(a["subject"], j, False).replace("\r", " ").replace("\n", " ")
    )
    m["Message-ID"] = make_msgid()
    url = BASE + "/unsubscribe/" + j["unsub"]
    body = clean(personalize(a["html"], j))
    body += f'<p><a href="{url}">Отписаться</a></p>'
    if not test:
        m["List-Unsubscribe"] = f"<{url}>"
        m["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
        body += f'<img src="{BASE}/open/{j["pixel"]}" width="1" height="1" alt="">'
    m.set_content(html.unescape(re.sub("<[^>]*>", " ", body)) + "\n" + url)
    m.add_alternative(body, subtype="html")
    return m


def deliver(cfg, m):
    ctx = ssl.create_default_context()
    host, port = cfg["host"], cfg["port"]
    s = (
        smtplib.SMTP_SSL(host, port, timeout=12, context=ctx)
        if cfg["mode"] == "TLS"
        else smtplib.SMTP(host, port, timeout=12)
    )
    try:
        if cfg["mode"] == "STARTTLS":
            s.starttls(context=ctx)
        if cfg["username"]:
            s.login(cfg["username"], cfg["password"])
        if m:
            s.send_message(m)
        else:
            s.noop()
    finally:
        s.close()


def tick():
    item = claim(time.time())
    if not item:
        return item is False
    j, a, cfg = item
    status, error = "SENT", None
    try:
        with db() as c:
            if c.execute(
                "SELECT 1 FROM blocked WHERE email=?", (j["email"],)
            ).fetchone():
                status = "SKIPPED"
        if status == "SENT":
            deliver(cfg, message(a, j))
    except Exception as exc:
        code = getattr(exc, "smtp_code", 0)
        if isinstance(exc, smtplib.SMTPRecipientsRefused):
            code = next(iter(exc.recipients.values()))[0]
        retry = (
            400 <= code < 500
            or isinstance(exc, ConnectionRefusedError)
            and not isinstance(exc, smtplib.SMTPServerDisconnected)
        )
        status = "QUEUED" if retry and j["tries"] < 2 else "FAILED"
        error = "SMTP " + str(code) if code else type(exc).__name__
    now = time.time()
    with db(True) as c:
        if (
            status == "QUEUED"
            and c.execute(
                "SELECT state FROM campaigns WHERE id=?", (j["cid"],)
            ).fetchone()[0]
            == "CANCELLED"
        ):
            status = "CANCELLED"
        c.execute(
            "UPDATE jobs SET status=?,error=?,ready=?,sent=? WHERE id=?",
            (
                status,
                error,
                now + 60 * 2 ** j["tries"],
                now if status == "SENT" else None,
                j["id"],
            ),
        )
    return True


if __name__ == "__main__":
    migrate()
    while True:
        if not tick():
            time.sleep(2)
