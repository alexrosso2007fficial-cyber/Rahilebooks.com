import os, re, sqlite3, secrets, time
from flask import (Flask, Blueprint, request, redirect, session, abort, flash,
                   send_from_directory, make_response, render_template, url_for, Response)
from jinja2 import DictLoader

# ============ SETTINGS (inhe badlo) ============
ADMIN_PASS = "admin123"                 # apna password
ADMIN_PATH = "meri-admin-9x7"           # admin ka chhupa address: /meri-admin-9x7
SECRET_KEY = "yaha-koi-lamba-random-text-likho-1234567890"
SITE_NAME = "Meri eBook Library"
# ===============================================

BASE = os.path.dirname(os.path.abspath(__file__))
FOLDER = os.path.join(BASE, "ebooks")
DB = os.path.join(BASE, "library.db")
os.makedirs(FOLDER, exist_ok=True)

app = Flask(__name__)
app.secret_key = SECRET_KEY
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_HTTPONLY"] = True


# ---------------- database ----------------
def q(sql, args=(), commit=False, one=False):
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    try:
        rows = c.execute(sql, args).fetchall()
        if commit:
            c.commit()
        return (rows[0] if rows else None) if one else rows
    finally:
        c.close()


def init():
    c = sqlite3.connect(DB)
    c.executescript("""
    CREATE TABLE IF NOT EXISTS cats(id INTEGER PRIMARY KEY, name TEXT UNIQUE);
    CREATE TABLE IF NOT EXISTS books(id INTEGER PRIMARY KEY, title TEXT, author TEXT,
      descr TEXT, cat_id INTEGER, file TEXT, premium INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS codes(code TEXT PRIMARY KEY, days INTEGER,
      started INTEGER DEFAULT 0, active INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
    """)
    try:
        c.execute("ALTER TABLE books ADD COLUMN premium INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass
    c.commit()
    c.close()


init()


def setting(k, default=""):
    r = q("SELECT v FROM settings WHERE k=?", (k,), one=True)
    return r["v"] if r else default


def code_ok(code, start=False):
    if not code:
        return False
    r = q("SELECT * FROM codes WHERE code=?", (code,), one=True)
    if not r or not r["active"]:
        return False
    started = r["started"]
    if started == 0:
        if not start:
            return False
        started = int(time.time())
        q("UPDATE codes SET started=? WHERE code=?", (started, code), True)
    return r["days"] == 0 or time.time() < started + r["days"] * 86400


def code_status(r):
    if not r["active"]:
        return "band"
    if r["started"] == 0:
        return "abhi use nahi hua"
    if r["days"] == 0:
        return "hamesha chalu"
    end = r["started"] + r["days"] * 86400
    if time.time() > end:
        return "expire ho gaya"
    return f"{int((end - time.time()) / 86400)} din baaki"


# ---------------- templates (HTML) ----------------
T = {}

T["base.html"] = """<!DOCTYPE html>
<html lang="hi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ title or site }}</title>
<link rel="stylesheet" href="/style.css">
</head>
<body>
<header class="top">
  <a class="logo" href="/">{{ site }}</a>
  <button id="theme" type="button" aria-label="Dark ya light mode">🌙</button>
</header>
<main>
{% with msgs = get_flashed_messages() %}{% for m in msgs %}<div class="flash">{{ m }}</div>{% endfor %}{% endwith %}
{% block body %}{% endblock %}
</main>
<footer>{{ site }}</footer>
<script src="/app.js"></script>
</body>
</html>"""

T["macros.html"] = """{% macro card(b) %}
<a class="book" href="/book/{{ b.id }}" data-t="{{ ((b.title or '') ~ ' ' ~ (b.author or ''))|lower }}">
  <div class="cover" style="--h:{{ (b.id * 47) % 360 }}">
    <span class="ct">{{ b.title }}</span>
    <span class="ca">{{ b.author }}</span>
    {% if b.premium %}<i class="pm">💎 Premium</i>{% endif %}
  </div>
</a>
{% endmacro %}"""

T["index.html"] = """{% extends "base.html" %}
{% from "macros.html" import card %}
{% block body %}
<section class="hero">
  <h1>Padhne ke liye ek poori library</h1>
  <p>Libraries chuno, book kholo aur download karo.</p>
  <input id="search" type="search" placeholder="Book ya author ka naam likho" autocomplete="off">
</section>

<h2>Libraries</h2>
<div class="shelf">
  {% for c in cats %}
  <a class="lib" href="/library/{{ c.id }}" data-t="{{ c.name|lower }}"><b>{{ c.name }}</b><small>{{ c.n }} books</small></a>
  {% else %}<p class="muted">Abhi koi library nahi bani.</p>{% endfor %}
</div>

<h2>Nayi books</h2>
<div class="grid">
  {% for b in books %}{{ card(b) }}{% else %}<p class="muted">Abhi koi book nahi hai.</p>{% endfor %}
</div>
<p id="none" class="muted" hidden>Is naam se kuch nahi mila.</p>
{% endblock %}"""

T["library.html"] = """{% extends "base.html" %}
{% from "macros.html" import card %}
{% block body %}
<p><a href="/">← Saari libraries</a></p>
<h1>{{ cat.name }}</h1>
<input id="search" type="search" placeholder="Is library me khojo" autocomplete="off">
<div class="grid">
  {% for b in books %}{{ card(b) }}{% else %}<p class="muted">Is library me abhi book nahi hai.</p>{% endfor %}
</div>
<p id="none" class="muted" hidden>Is naam se kuch nahi mila.</p>
{% endblock %}"""

T["book.html"] = """{% extends "base.html" %}
{% from "macros.html" import card %}
{% block body %}
<p><a href="/library/{{ b.cat_id }}">← {{ b.cname }}</a></p>
<div class="detail">
  <div class="grid one">{{ card(b) }}</div>
  <div>
    <h1>{{ b.title }}</h1>
    <p class="muted">{{ b.author }}</p>
    <p>{{ b.descr }}</p>
    {% if b.premium and not access %}
      <div class="box gold">
        <b>💎 Ye Premium book hai</b>
        <p>{{ contact or "Code lene ke liye admin se sampark karo." }}</p>
        <form method="post" action="/unlock/{{ b.id }}">
          <input name="code" placeholder="Access code likho" autocomplete="off" required>
          <button>Book kholo</button>
        </form>
      </div>
    {% else %}
      <a class="btn" href="/download/{{ b.id }}">Download karo</a>
    {% endif %}
  </div>
</div>
{% endblock %}"""

T["login.html"] = """{% extends "base.html" %}
{% block body %}
<div class="box narrow">
  <h2>Admin login</h2>
  <form method="post">
    <input type="password" name="pw" placeholder="Password" required>
    <button>Login karo</button>
  </form>
</div>
{% endblock %}"""

T["admin.html"] = """{% extends "base.html" %}
{% block body %}
<div class="bar"><h1>Admin panel</h1>
  <span><a href="/" target="_blank">Site dekho</a> · <a href="{{ url_for('admin.logout') }}">Logout</a></span></div>

<section class="box"><h3>Nayi library</h3>
  <form method="post" action="{{ url_for('admin.addcat') }}" class="inline">
    <input name="name" placeholder="Jaise: Kahani, Padhai, Dharm" required><button>Library banao</button>
  </form>
  {% for c in cats %}<span class="chip">{{ c.name }}</span>{% endfor %}
</section>

<section class="box"><h3>Book upload</h3>
{% if cats %}
  <form method="post" action="{{ url_for('admin.upload') }}" enctype="multipart/form-data">
    <select name="cat_id">{% for c in cats %}<option value="{{ c.id }}">{{ c.name }}</option>{% endfor %}</select>
    <input name="title" placeholder="Book ka naam" required>
    <input name="author" placeholder="Author">
    <textarea name="descr" rows="3" placeholder="Book ke baare me likho"></textarea>
    <input type="file" name="file" required>
    <label class="check"><input type="checkbox" name="premium" value="1"> 💎 Premium rakho</label>
    <button>Upload karo</button>
  </form>
{% else %}<p class="muted">Pehle upar se library banao.</p>{% endif %}
</section>

<section class="box"><h3>Saari books ({{ books|length }})</h3>
  {% for b in books %}
  <div class="row">
    <div><b>{{ b.title }}</b><small>{{ b.cname }} · {{ "💎 Premium" if b.premium else "Free" }}</small></div>
    <form method="post" action="{{ url_for('admin.toggle', bid=b.id) }}"><button class="ghost">{{ "Premium band" if b.premium else "Premium karo" }}</button></form>
    <form method="post" action="{{ url_for('admin.delbook', bid=b.id) }}" data-confirm="Ye book delete kar du?"><button class="danger">Delete</button></form>
  </div>
  {% else %}<p class="muted">Abhi koi book nahi.</p>{% endfor %}
</section>

<section class="box"><h3>Premium codes</h3>
  <form method="post" action="{{ url_for('admin.newcode') }}" class="inline">
    <input name="days" type="number" min="0" value="30" placeholder="Din (0 = hamesha)"><button>Naya code banao</button>
  </form>
  {% for c in codes %}
  <div class="row">
    <div><b class="code">{{ c.code }}</b><small>{{ c.days or "hamesha" }} din · {{ c.status }}</small></div>
    <form method="post" action="{{ url_for('admin.togcode', code=c.code) }}"><button class="ghost">Band / Chalu</button></form>
    <form method="post" action="{{ url_for('admin.delcode', code=c.code) }}" data-confirm="Code delete karu?"><button class="danger">Delete</button></form>
  </div>
  {% endfor %}
</section>

<section class="box"><h3>Premium ka message</h3>
  <form method="post" action="{{ url_for('admin.setcontact') }}">
    <textarea name="contact" rows="2" placeholder="Jaise: Code ke liye WhatsApp karo 98xxxxxxxx">{{ contact }}</textarea>
    <button>Save karo</button>
  </form>
</section>
{% endblock %}"""

app.jinja_env.loader = DictLoader(T)

# ---------------- CSS ----------------
CSS = """
:root{--bg:#f4f5f1;--card:#fff;--ink:#1c2a26;--muted:#66736e;--line:#dfe3dc;
--green:#1f4a3d;--green2:#2b6553;--gold:#b8892f;--goldbg:#fbf4e3;--red:#a8382f}
[data-theme=dark]{--bg:#121a17;--card:#1b2622;--ink:#e8eee9;--muted:#93a39b;--line:#2c3a35;
--green:#3f8a72;--green2:#52a287;--goldbg:#2a2415}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
h1,h2,h3,.logo,.ct{font-family:Georgia,'Times New Roman',serif}
h1{font-size:1.8rem;line-height:1.2;margin:.4em 0}
h2{font-size:1.25rem;margin:1.6em 0 .6em}
a{color:var(--green2);text-decoration:none}
main{max-width:860px;margin:auto;padding:14px 16px 40px}
.top{display:flex;justify-content:space-between;align-items:center;padding:12px 16px;background:var(--green);color:#fff}
.logo{color:#fff;font-size:1.25rem;font-weight:bold}
#theme{background:transparent;border:1px solid rgba(255,255,255,.4);color:#fff;border-radius:8px;padding:6px 10px;width:auto;margin:0}
footer{text-align:center;color:var(--muted);padding:20px;font-size:.85rem}
.hero{padding:22px 0 6px}
.hero p{color:var(--muted);margin:.2em 0 1em}
input,select,textarea,button{width:100%;font:inherit;padding:11px 12px;margin:5px 0;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink)}
input:focus,select:focus,textarea:focus,button:focus-visible,a:focus-visible{outline:2px solid var(--gold);outline-offset:1px}
button,.btn{background:var(--green);color:#fff;border:0;cursor:pointer;font-weight:600;display:inline-block;text-align:center;padding:11px 18px;border-radius:8px}
button.ghost{background:transparent;color:var(--green2);border:1px solid var(--green2)}
button.danger{background:transparent;color:var(--red);border:1px solid var(--red)}
.btn{width:auto;color:#fff;margin-top:8px}
.shelf{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}
.lib{background:var(--card);border:1px solid var(--line);border-left:5px solid var(--gold);border-radius:8px;padding:12px;color:var(--ink);display:flex;flex-direction:column}
.lib small{color:var(--muted)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:14px}
.grid.one{grid-template-columns:150px}
.book{display:block}
.cover{position:relative;aspect-ratio:2/3;border-radius:4px 10px 10px 4px;padding:14px 10px 10px 16px;color:#fff;display:flex;flex-direction:column;justify-content:space-between;
background:linear-gradient(135deg,hsl(var(--h),45%,32%),hsl(var(--h),50%,22%));
box-shadow:inset 7px 0 0 rgba(0,0,0,.25),0 4px 10px rgba(0,0,0,.22);overflow:hidden}
.ct{font-size:1.02rem;font-weight:bold;line-height:1.2;word-break:break-word}
.ca{font-size:.78rem;opacity:.85}
.pm{position:absolute;top:0;right:0;background:var(--gold);color:#fff;font-style:normal;font-size:.68rem;padding:2px 7px;border-radius:0 10px 0 8px}
.detail{display:grid;grid-template-columns:150px 1fr;gap:20px;align-items:start}
@media(max-width:520px){.detail{grid-template-columns:1fr}.grid.one{grid-template-columns:150px}}
.box{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px;margin:14px 0}
.box h3{margin:0 0 8px}
.box.gold{background:var(--goldbg);border-color:var(--gold)}
.narrow{max-width:360px;margin:40px auto}
.row{display:flex;gap:8px;align-items:center;border-top:1px solid var(--line);padding:9px 0;flex-wrap:wrap}
.row>div{flex:1 1 160px}.row small{display:block;color:var(--muted)}
.row form{flex:0 0 auto}.row button{width:auto;padding:7px 12px;margin:0}
.inline{display:flex;gap:8px;flex-wrap:wrap}.inline input{flex:1 1 160px}.inline button{width:auto}
.chip{display:inline-block;background:var(--bg);border:1px solid var(--line);border-radius:20px;padding:2px 12px;margin:6px 6px 0 0;font-size:.9rem}
.check{display:flex;gap:8px;align-items:center;margin:6px 0}.check input{width:auto;margin:0}
.code{font-family:monospace;letter-spacing:1px}
.bar{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px}
.flash{background:var(--goldbg);border:1px solid var(--gold);padding:10px 12px;border-radius:8px;margin:10px 0}
.muted{color:var(--muted)}
[hidden]{display:none!important}
"""

# ---------------- JavaScript ----------------
JS = """
(function(){
  var root = document.documentElement, btn = document.getElementById('theme');
  var t = null;
  try { t = localStorage.getItem('theme'); } catch(e) {}
  if (!t && window.matchMedia && matchMedia('(prefers-color-scheme: dark)').matches) t = 'dark';
  function apply(v){ root.setAttribute('data-theme', v); if (btn) btn.textContent = v === 'dark' ? '☀️' : '🌙'; }
  apply(t || 'light');
  if (btn) btn.addEventListener('click', function(){
    var v = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    apply(v); try { localStorage.setItem('theme', v); } catch(e) {}
  });

  var s = document.getElementById('search');
  if (s) s.addEventListener('input', function(){
    var w = s.value.trim().toLowerCase(), shown = 0;
    document.querySelectorAll('[data-t]').forEach(function(el){
      var ok = !w || el.getAttribute('data-t').indexOf(w) > -1;
      el.hidden = !ok; if (ok) shown++;
    });
    var n = document.getElementById('none'); if (n) n.hidden = shown > 0;
  });

  document.querySelectorAll('form[data-confirm]').forEach(function(f){
    f.addEventListener('submit', function(e){ if (!confirm(f.getAttribute('data-confirm'))) e.preventDefault(); });
  });
})();
"""


@app.route("/style.css")
def style():
    return Response(CSS, mimetype="text/css")


@app.route("/app.js")
def script():
    return Response(JS, mimetype="application/javascript")


@app.context_processor
def inject():
    return {"site": SITE_NAME}


# ---------------- public site ----------------
@app.route("/")
def index():
    cats = q("SELECT c.id,c.name,COUNT(b.id) AS n FROM cats c LEFT JOIN books b ON b.cat_id=c.id GROUP BY c.id")
    books = q("SELECT * FROM books ORDER BY id DESC LIMIT 60")
    return render_template("index.html", cats=cats, books=books)


@app.route("/library/<int:cid>")
def library(cid):
    cat = q("SELECT * FROM cats WHERE id=?", (cid,), one=True) or abort(404)
    books = q("SELECT * FROM books WHERE cat_id=? ORDER BY id DESC", (cid,))
    return render_template("library.html", cat=cat, books=books, title=cat["name"])


def has_access():
    return code_ok(request.cookies.get("pc", ""))


@app.route("/book/<int:bid>")
def book(bid):
    b = q("SELECT b.*, c.name AS cname FROM books b LEFT JOIN cats c ON c.id=b.cat_id WHERE b.id=?",
          (bid,), one=True) or abort(404)
    return render_template("book.html", b=b, access=has_access(),
                           contact=setting("contact"), title=b["title"])


@app.route("/unlock/<int:bid>", methods=["POST"])
def unlock(bid):
    code = request.form.get("code", "").strip().upper()
    if code_ok(code, start=True):
        r = make_response(redirect(f"/book/{bid}"))
        r.set_cookie("pc", code, max_age=31536000, httponly=True, samesite="Lax")
        return r
    flash("❌ Code galat hai ya expire ho gaya.")
    return redirect(f"/book/{bid}")


@app.route("/download/<int:bid>")
def download(bid):
    b = q("SELECT file,premium FROM books WHERE id=?", (bid,), one=True) or abort(404)
    if b["premium"] and not has_access():
        return redirect(f"/book/{bid}")
    return send_from_directory(FOLDER, b["file"], as_attachment=True,
                               download_name=b["file"].split("_", 1)[-1])


# ---------------- admin (chhupa address) ----------------
admin = Blueprint("admin", __name__, url_prefix="/" + ADMIN_PATH)


def need_admin(f):
    def w(*a, **k):
        if not session.get("admin"):
            return redirect(url_for("admin.login"))
        return f(*a, **k)
    w.__name__ = f.__name__
    return w


@admin.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        if secrets.compare_digest(request.form.get("pw", ""), ADMIN_PASS):
            session["admin"] = True
            return redirect(url_for("admin.home"))
        time.sleep(1.5)
        flash("❌ Galat password")
    return render_template("login.html", title="Admin login")


@admin.route("/logout")
def logout():
    session.clear()
    return redirect("/")


@admin.route("/")
@need_admin
def home():
    cats = q("SELECT * FROM cats ORDER BY name")
    books = q("SELECT b.*, c.name AS cname FROM books b LEFT JOIN cats c ON c.id=b.cat_id ORDER BY b.id DESC")
    codes = [dict(r, status=code_status(r)) for r in q("SELECT * FROM codes ORDER BY rowid DESC")]
    return render_template("admin.html", cats=cats, books=books, codes=codes,
                           contact=setting("contact"), title="Admin panel")


@admin.route("/addcat", methods=["POST"])
@need_admin
def addcat():
    n = request.form.get("name", "").strip()
    if n:
        q("INSERT OR IGNORE INTO cats(name) VALUES(?)", (n,), True)
        flash("✅ Library ban gayi")
    return redirect(url_for("admin.home"))


@admin.route("/upload", methods=["POST"])
@need_admin
def upload():
    f = request.files.get("file")
    title = request.form.get("title", "").strip()
    if not f or not f.filename or not title:
        flash("❌ Book ka naam aur file dono chahiye")
        return redirect(url_for("admin.home"))
    safe = secrets.token_hex(4) + "_" + re.sub(r"[^\w.\-]", "_", os.path.basename(f.filename))
    f.save(os.path.join(FOLDER, safe))
    q("INSERT INTO books(title,author,descr,cat_id,file,premium) VALUES(?,?,?,?,?,?)",
      (title, request.form.get("author", "").strip(), request.form.get("descr", "").strip(),
       int(request.form["cat_id"]), safe, 1 if request.form.get("premium") else 0), True)
    flash("✅ Book upload ho gayi")
    return redirect(url_for("admin.home"))


@admin.route("/toggle/<int:bid>", methods=["POST"])
@need_admin
def toggle(bid):
    q("UPDATE books SET premium=1-premium WHERE id=?", (bid,), True)
    return redirect(url_for("admin.home"))


@admin.route("/delbook/<int:bid>", methods=["POST"])
@need_admin
def delbook(bid):
    r = q("SELECT file FROM books WHERE id=?", (bid,), one=True)
    q("DELETE FROM books WHERE id=?", (bid,), True)
    if r:
        try:
            os.remove(os.path.join(FOLDER, r["file"]))
        except OSError:
            pass
    return redirect(url_for("admin.home"))


@admin.route("/newcode", methods=["POST"])
@need_admin
def newcode():
    try:
        days = max(0, int(request.form.get("days", "0") or 0))
    except ValueError:
        days = 0
    q("INSERT INTO codes(code,days) VALUES(?,?)", (secrets.token_hex(3).upper(), days), True)
    return redirect(url_for("admin.home"))


@admin.route("/togcode/<code>", methods=["POST"])
@need_admin
def togcode(code):
    q("UPDATE codes SET active=1-active WHERE code=?", (code,), True)
    return redirect(url_for("admin.home"))


@admin.route("/delcode/<code>", methods=["POST"])
@need_admin
def delcode(code):
    q("DELETE FROM codes WHERE code=?", (code,), True)
    return redirect(url_for("admin.home"))


@admin.route("/setcontact", methods=["POST"])
@need_admin
def setcontact():
    q("INSERT OR REPLACE INTO settings(k,v) VALUES('contact',?)", (request.form.get("contact", ""),), True)
    flash("✅ Save ho gaya")
    return redirect(url_for("admin.home"))


app.register_blueprint(admin)

if __name__ == "__main__":
    print("Site  : http://localhost:8000")
    print("Admin : http://localhost:8000/" + ADMIN_PATH + "/login")
    app.run(host="0.0.0.0", port=8000)
