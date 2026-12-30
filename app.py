import base64
import csv
import json
import os
import re
import secrets
import sqlite3
import tempfile
import time
from pathlib import Path

from flask import (
    Flask,
    Response,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
)

import engine as e

app = Flask(__name__)
app.secret_key = os.environ["SECRET_KEY"]
PASSWORD = os.environ["ADMIN_PASSWORD"]
if len(PASSWORD) < 12 or len(app.secret_key) < 32:
    raise RuntimeError("Слишком короткие секреты")
app.config.update(
    MAX_CONTENT_LENGTH=3_000_000,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=e.BASE.startswith("https:"),
    PERMANENT_SESSION_LIFETIME=28800,
)
e.migrate()


@app.before_request
def guard():
    if request.path == "/favicon.ico":
        return "", 204
    if request.endpoint in ("pixel", "remove", "static"):
        return None
    session.setdefault("csrf", e.token())
    if request.method == "POST" and request.form.get("csrf") != session["csrf"]:
        abort(403)
    if request.endpoint != "login" and not session.get("admin"):
        return redirect("/login")
    return None


@app.after_request
def protect(r):
    r.headers.update(
        {
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        }
    )
    return r


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        if secrets.compare_digest(request.form["password"].encode(), PASSWORD.encode()):
            session.clear()
            session.update(admin=True, csrf=e.token())
            session.permanent = True
            return redirect("/")
        time.sleep(1)
        flash("Неверный пароль")
    return render_template("page.html", page="login")


@app.get("/open/<key>")
def pixel(key):
    now = time.time()
    with e.db(True) as c:
        c.execute(
            "UPDATE jobs SET opens=opens+1,firstOpen=coalesce(firstOpen,?),lastOpen=? WHERE pixel=? AND tries>0",
            (now, now, key),
        )
    return Response(
        base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"),
        mimetype="image/gif",
    )


@app.route("/unsubscribe/<key>", methods=["GET", "POST"])
def remove(key):
    if key == "test":
        return "Тестовое письмо. Подписка не изменена."
    if request.method == "GET":
        return '<form method="post"><button>Подтвердить отписку</button></form>'
    with e.db(True) as c:
        c.execute(
            "INSERT OR IGNORE INTO blocked SELECT email,'UNSUBSCRIBED' FROM jobs WHERE unsub=?",
            (key,),
        )
    return "Заявка на отписку обработана."


def audience_hash(rows):
    import hashlib

    return hashlib.sha256(json.dumps([list(i) for i in rows]).encode()).hexdigest()


stats = """SELECT a.*, count(j.id) total,count(j.sent) delivered,count(j.firstOpen) opened,
 coalesce(sum(opens),0) views, count(case when status='FAILED' then 1 end) failed,
 count(case when status='QUEUED' then 1 end) pending,count(case when status='SENDING' then 1 end) active
 FROM campaigns a LEFT JOIN jobs j ON a.id=j.cid """


@app.get("/")
@app.get("/<page>")
def screen(page="dashboard"):
    if page not in [
        "dashboard",
        "contacts",
        "lists",
        "campaigns",
        "settings",
        "compose",
        "detail",
    ]:
        abort(404)
    args = request.args
    cid = args.get("id", 0, type=int)
    lid = args.get("list", 0, type=int)
    page_no = max(1, args.get("p", 1, type=int))
    search = "%" + args.get("q", "") + "%"
    status = args.get("status", "")
    with e.db() as c:

        def allrows(sql, *params):
            return c.execute(sql, params).fetchall()

        lists = allrows(
            "SELECT lists.*,count(email) n FROM lists LEFT JOIN members ON lid=id GROUP BY id ORDER BY name"
        )
        ctx = dict(
            page=page,
            lists=lists,
            cfg={
                k: v
                for k, v in e.config(c).items()
                if k not in ("username", "password")
            },
            limit=e.LIMIT,
            lid=lid,
            num=page_no,
        )
        if page in ("dashboard", "campaigns"):
            ctx.update(
                campaigns=allrows(stats + " GROUP BY a.id ORDER BY a.id DESC"),
                contacts=allrows("SELECT count(*) FROM contacts")[0][0],
                recent=allrows(
                    "SELECT count(*) FROM jobs WHERE sent>?", time.time() - 86400
                )[0][0],
            )
        if page == "contacts":
            ctx.update(
                people=allrows(
                    """SELECT contacts.*,reason FROM contacts LEFT JOIN blocked USING(email)
            WHERE email LIKE ? AND (?=0 OR email IN (SELECT email FROM members WHERE lid=?)) ORDER BY email LIMIT 51 OFFSET ?""",
                    search,
                    lid,
                    lid,
                    (page_no - 1) * 50,
                ),
                blocked=allrows(
                    "SELECT * FROM blocked WHERE email LIKE ? LIMIT 100", search
                ),
            )
        if page in ("compose", "detail"):
            a = c.execute(stats + " WHERE a.id=? GROUP BY a.id", (cid,)).fetchone()
            if not a and (cid or page == "detail"):
                abort(404)
            ctx.update(a=a, chosen=json.loads(a["targets"]) if a else [])
            if page == "detail":
                people, total, unique = (
                    e.audience(c, a["targets"]) if a["state"] == "DRAFT" else ([], 0, 0)
                )
                ctx.update(
                    count=len(people),
                    total=total,
                    unique=unique,
                    digest=audience_hash(people),
                    preview=e.personalize(
                        a["html"],
                        people[0]
                        if people
                        else dict(
                            firstName="Анна", lastName="", email="anna@example.com"
                        ),
                    ),
                    jobs=allrows(
                        "SELECT * FROM jobs WHERE cid=? AND email LIKE ? AND (?='' OR status=?) ORDER BY id LIMIT 51 OFFSET ?",
                        cid,
                        search,
                        status,
                        status,
                        (page_no - 1) * 50,
                    ),
                )
    return render_template("page.html", **ctx)


def field(k):
    s = request.form.get(k, "").strip()
    if not s or len(s) > 255 or "\n" in s or "\r" in s:
        raise ValueError("Проверьте поле " + k)
    return s


def send_test(cfg, a, recipient):
    m = None
    with e.db(True) as c:
        if recipient:
            email = e.address(recipient)
            if c.execute("SELECT 1 FROM blocked WHERE email=?", (email,)).fetchone():
                raise ValueError("Адрес исключён")
            p = c.execute("SELECT * FROM contacts WHERE email=?", (email,)).fetchone()
            j = dict(p) if p else dict(email=email, firstName="", lastName="")
            j["unsub"] = "test"
            m = e.message(a, j, True)
            if not e.reserve(c, time.time()):
                raise ValueError("Лимит исчерпан")
    try:
        e.deliver(cfg, m)
    except Exception:
        raise ValueError(
            "Ошибка SMTP. Проверьте сервер, порт и данные входа."
        ) from None
    flash("Тест принят SMTP" if m else "SMTP подключён")


@app.post("/do/<op>")
def action(op):
    f = request.form
    cid = f.get("id", 0, type=int)
    lid = f.get("lid", 0, type=int)
    dest = "/detail?id=" + str(cid) if cid else "/"
    try:
        if op == "logout":
            session.clear()
            return redirect("/login")
        if op in ("test", "connect"):
            with e.db() as c:
                cfg = e.config(c)
                a = (
                    c.execute("SELECT * FROM campaigns WHERE id=?", (cid,)).fetchone()
                    if cid
                    else dict(
                        cfg, subject="Проверка SMTP", html="<p>Тестовое письмо</p>"
                    )
                )
            send_test(cfg, a, field("recipient") if op == "test" else "")
            return redirect(dest if cid else "/settings")
        with e.db(True) as c:
            if op == "settings":
                cfg = e.config(c)
                if (
                    cfg["host"] != field("host")
                    and cfg["password"]
                    and not (
                        f.get("reset") or (f.get("username") and f.get("password"))
                    )
                ):
                    raise ValueError(
                        "Для нового сервера укажите логин и пароль заново или сбросьте их"
                    )
                for k in ("host", "mode", "sender"):
                    cfg[k] = field(k)
                cfg.update(
                    port=int(field("port")),
                    address=e.address(field("address")),
                    reply=e.address(f["reply"]) if f.get("reply") else "",
                )
                if (
                    cfg["mode"] not in ("TLS", "STARTTLS", "NONE")
                    or not 1 <= cfg["port"] <= 65535
                ):
                    raise ValueError("Проверьте настройки")
                if f.get("reset"):
                    cfg.update(username="", password="")
                for k in ("username", "password"):
                    if f.get(k):
                        cfg[k] = f[k]
                if cfg["mode"] == "NONE" and (cfg["username"] or cfg["password"]):
                    raise ValueError("Для авторизации требуется шифрование")
                e.save_config(c, cfg)
                dest = "/settings"
            elif op in ("create", "rename", "drop"):
                if op == "create":
                    c.execute("INSERT INTO lists(name) VALUES(?)", (field("name"),))
                elif op == "rename":
                    c.execute(
                        "UPDATE lists SET name=? WHERE id=?", (field("name"), lid)
                    )
                else:
                    c.execute("DELETE FROM lists WHERE id=?", (lid,))
                dest = "/lists"
            elif op in ("import", "map", "edit", "delete", "block"):
                dest = "/contacts?list=" + str(lid)
                if op == "block":
                    c.execute(
                        "INSERT OR IGNORE INTO blocked VALUES(?,'MANUAL')",
                        (e.address(field("email")),),
                    )
                elif op == "delete":
                    c.executemany(
                        "DELETE FROM contacts WHERE email=?",
                        [(x,) for x in f.getlist("selected")],
                    )
                elif op == "edit":
                    c.execute(
                        "UPDATE contacts SET email=?,firstName=?,lastName=? WHERE email=?",
                        (
                            e.address(field("email")),
                            f["firstName"][:100],
                            f["lastName"][:100],
                            field("old"),
                        ),
                    )
                else:
                    if not c.execute(
                        "SELECT 1 FROM lists WHERE id=?", (lid,)
                    ).fetchone():
                        raise ValueError("Выберите список")
                    file = request.files.get("file")
                    if op == "map":
                        path = Path(tempfile.gettempdir()) / (
                            "mail-" + session.pop("upload", "missing")
                        )
                        data = path.read_text(encoding="utf8")
                        path.unlink()
                        table, _ = e.parse_csv(
                            data, {"comma": ",", "tab": "\t", "semi": ";"}[field("sep")]
                        )
                        names = f.getlist("col")
                        if names.count("email") != 1:
                            raise ValueError("Выберите одну колонку email")
                        mapped = [
                            dict(zip(names, row))
                            for row in table[int(bool(f.get("header"))) :]
                        ]
                        rows = [
                            (
                                d.get("email", ""),
                                d.get("firstName", ""),
                                d.get("lastName", ""),
                            )
                            for d in mapped
                        ]
                    elif file and (file.filename or "").lower().endswith(".csv"):
                        data = file.read().decode("utf-8-sig")
                        if not data.strip():
                            raise ValueError("Пустой CSV")
                        table, sep = e.parse_csv(data)
                        if len(table) > 20001 or max(map(len, table)) > 60:
                            raise ValueError("Слишком большой CSV")
                        with tempfile.NamedTemporaryFile(
                            prefix="mail-", delete=False
                        ) as tmp:
                            tmp.write(data.encode())
                            session["upload"] = Path(tmp.name).name[5:]
                        head = table[0]
                        cols = []
                        for name in head:
                            key = name.strip().lower().replace("_", "").replace(" ", "")
                            cols.append(
                                "email"
                                if "@" in key or key in ("email", "e-mail", "почта")
                                else "firstName"
                                if key in ("name", "firstname", "имя")
                                else "lastName"
                                if key in ("lastname", "фамилия")
                                else ""
                            )
                        return render_template(
                            "page.html",
                            page="map",
                            table=table[:5],
                            cols=cols,
                            lid=lid,
                            header=not any("@" in x for x in head),
                            sep=sep,
                        )
                    else:
                        if file and not (file.filename or "").lower().endswith(".txt"):
                            raise ValueError("Выберите TXT или CSV")
                        text = file.read().decode("utf-8-sig") if file else f["text"]
                        rows = [
                            (x, f.get("firstName", ""), f.get("lastName", ""))
                            for x in re.split(r"[\s,;]+", text.strip())
                        ]
                    if len(rows) > 20000:
                        raise ValueError("Максимум 20 000 строк")
                    flash(
                        "Добавлено %d · Дубли %d · Ошибки %d · Пропущено %d"
                        % tuple(e.ingest(c, lid, rows))
                    )
                    return redirect(dest)
            elif op == "draft":
                targets = {
                    r["id"]: r["name"]
                    for r in c.execute("SELECT * FROM lists")
                    if str(r["id"]) in f.getlist("lists")
                }
                if not targets:
                    raise ValueError("Выберите список")
                source = f["source"]
                body = e.clean(source)
                if not re.sub("<[^>]*>", "", body).strip():
                    raise ValueError("Введите текст")
                vals = (
                    field("name"),
                    field("subject"),
                    field("sender"),
                    e.address(field("address")),
                    e.address(f["reply"]) if f.get("reply") else "",
                    source,
                    body,
                    json.dumps(list(targets)),
                )
                if cid:
                    if not c.execute(
                        "UPDATE campaigns SET name=?,subject=?,sender=?,address=?,reply=?,source=?,html=?,targets=? WHERE id=? AND state='DRAFT'",
                        (*vals, cid),
                    ).rowcount:
                        raise ValueError("Черновик закрыт")
                else:
                    cid = c.execute(
                        "INSERT INTO campaigns(name,subject,sender,address,reply,source,html,targets,created) VALUES(?,?,?,?,?,?,?,?,?)",
                        (*vals, time.time()),
                    ).lastrowid
                dest = "/detail?id=" + str(cid)
            elif op == "launch":
                if not c.execute("SELECT 1 FROM smtp").fetchone():
                    raise ValueError("Сначала сохраните SMTP в настройках")
                a = c.execute("SELECT * FROM campaigns WHERE id=?", (cid,)).fetchone()
                people = e.audience(c, a["targets"])[0]
                if f.get("digest") != audience_hash(people):
                    raise ValueError("Получатели изменились, проверьте ещё раз")
                e.launch(
                    c,
                    cid,
                    field("when") if field("mode") != "now" else "",
                    time.time(),
                    len(people),
                )
            elif op in ("pause", "resume", "cancel", "move"):
                e.change(c, cid, op, time.time(), f.get("when", ""))
            else:
                abort(404)
        flash("Сохранено")
        return redirect(dest)
    except (
        UnicodeError,
        csv.Error,
        sqlite3.IntegrityError,
        FileNotFoundError,
        KeyError,
    ):
        return (
            "Проверьте формат UTF-8, уникальность и поля. Вернитесь назад и повторите.",
            400,
        )
    except ValueError as err:
        return render_template("page.html", page="error", error=str(err)), 400


if __name__ == "__main__":
    from waitress import serve

    serve(app, host=os.getenv("BIND", "127.0.0.1"), port=8080)
