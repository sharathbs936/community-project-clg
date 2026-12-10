import io, os, secrets
from functools import wraps
import sqlite3, qrcode
from flask import Flask, g, request, session, redirect, url_for, render_template, flash, abort, send_file
from werkzeug.security import generate_password_hash, check_password_hash
import features, plus, more

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY") or secrets.token_hex(32)
if os.getenv("PRODUCTION"):
    if not os.getenv("SECRET_KEY"):
        raise RuntimeError("Set SECRET_KEY before running in production.")
    from werkzeug.middleware.proxy_fix import ProxyFix  # correct https links behind the host's proxy
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
app.config.update(SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE") == "1")
DB_PATH = os.getenv("DB_PATH") or os.path.join(os.path.dirname(__file__), "greentrack.db")
STATUSES = ["Healthy", "Needs watering", "Needs maintenance", "Damaged", "Dead", "Unverified"]
STAFF = ("admin", "coordinator")

def query(sql, args=(), one=False):
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH, isolation_level=None)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    c = g.db.execute(sql.replace("%s", "?"), args)
    if sql.lstrip().upper().startswith("SELECT"):
        return c.fetchone() if one else c.fetchall()
    return c.lastrowid

@app.teardown_appcontext
def close(_):
    if "db" in g:
        g.db.close()

@app.before_request
def load_user():
    session.setdefault("csrf", secrets.token_hex(16))
    if request.method == "POST" and request.form.get("csrf") != session["csrf"]:
        abort(400)
    g.user = None
    if "uid" in session:
        g.user = query("SELECT * FROM users WHERE id=%s", (session["uid"],), True)

def login_required(*roles):
    def wrap(f):
        @wraps(f)
        def inner(*a, **kw):
            if not g.user:
                return redirect(url_for("login"))
            if roles and g.user["role"] not in roles:
                abort(403)
            return f(*a, **kw)
        return inner
    return wrap

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        f = request.form
        email = f["email"].strip().lower()
        u = query("SELECT * FROM users WHERE email=%s", (email,), True)
        if f["action"] == "register":
            if u or not f["name"].strip() or len(f["password"]) < 8:
                flash("Use a name, a new email and a password of 8+ characters.")
                return redirect(url_for("login"))
            uid = query("INSERT INTO users(name,email,password) VALUES(%s,%s,%s)",
                        (f["name"].strip(), email, generate_password_hash(f["password"])))
        elif u and check_password_hash(u["password"], f["password"]):
            uid = u["id"]
        else:
            flash("Email or password is incorrect.")
            return redirect(url_for("login"))
        session.clear()
        session["uid"] = uid
        return redirect(url_for("dashboard"))
    return render_template("login.html")

@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/")
@login_required()
def dashboard():
    if g.user["role"] == "volunteer":
        return more.volunteer_home(query)
    counts = {s: 0 for s in STATUSES}
    for r in query("SELECT status, COUNT(*) n FROM trees GROUP BY status"):
        counts[r["status"]] = r["n"]
    total = sum(counts.values())
    alive = total - counts["Dead"] - counts["Unverified"]
    stats = {
        "Locations": query("SELECT COUNT(*) n FROM locations", one=True)["n"],
        "Trees planted": total, "Surviving": alive, "Dead": counts["Dead"],
        "Unverified": counts["Unverified"],
        "Need attention": sum(counts[s] for s in STATUSES[1:4]),
        "Pending tasks": query("SELECT COUNT(*) n FROM tasks WHERE status!='Done'", one=True)["n"],
        "Volunteers": query("SELECT COUNT(*) n FROM users WHERE role='volunteer'", one=True)["n"]}
    recent = query("""SELECT u.*, p.name FROM updates u JOIN users p ON p.id=u.user_id
                      ORDER BY u.id DESC LIMIT 8""")
    return render_template("dashboard.html", stats=stats, counts=counts, recent=recent,
                           rate=round(alive * 100 / total, 1) if total else 0)

@app.route("/locations", methods=["GET", "POST"])
@login_required()
def locations():
    if request.method == "POST":
        if g.user["role"] not in STAFF:
            abort(403)
        f = request.form
        try:
            lat, lng, area = float(f["lat"]), float(f["lng"]), int(f["area_sqm"])
            if not (-90 <= lat <= 90 and -180 <= lng <= 180 and area > 0 and f["name"].strip()):
                raise ValueError
        except ValueError:
            flash("Enter a name, a point on the map and a positive area.")
        else:
            lid = query("""INSERT INTO locations(name,description,lat,lng,area_sqm,soil_notes)
                     VALUES(%s,%s,%s,%s,%s,%s)""",
                  (f["name"].strip(), f["description"], lat, lng, area, f["soil_notes"]))
            more.save_location(query, lid, f)
        return redirect(url_for("locations"))
    rows = query("SELECT * FROM locations ORDER BY name")
    points = [dict(name=r["name"], lat=float(r["lat"]), lng=float(r["lng"])) for r in rows]
    return render_template("locations.html", rows=rows, points=points)

@app.route("/trees", methods=["GET", "POST"])
@login_required()
def trees():
    if request.method == "POST":
        f = request.form
        loc = query("SELECT id FROM locations WHERE id=%s", (f["location_id"],), True)
        vid = f.get("volunteer_id") if g.user["role"] in STAFF else g.user["id"]
        vol = query("SELECT id FROM users WHERE id=%s", (vid,), True)
        if not (loc and vol and f["species"].strip() and f["planted_on"]):
            flash("Fill in every field.")
            return redirect(url_for("trees"))
        tid = query("INSERT INTO trees(species,location_id,planted_on,volunteer_id) VALUES(%s,%s,%s,%s)",
                    (f["species"].strip(), loc["id"], f["planted_on"], vol["id"]))
        more.save_tree(query, tid, f)
        return redirect(url_for("tree", tid=tid))
    sql = "SELECT t.*, l.name location FROM trees t JOIN locations l ON l.id=t.location_id"
    args = ()
    if g.user["role"] == "volunteer":
        sql, args = sql + " WHERE volunteer_id=%s", (g.user["id"],)
    return render_template("trees.html", rows=query(sql + " ORDER BY t.id DESC", args),
        locations=query("SELECT * FROM locations"), users=query("SELECT id,name FROM users"))

@app.route("/tree/<int:tid>", methods=["GET", "POST"])
def tree(tid):  # public to view, so a scanned QR code works
    t = query("""SELECT t.*, l.name location, l.lat site_lat, l.lng site_lng, p.name volunteer FROM trees t
        JOIN locations l ON l.id=t.location_id JOIN users p ON p.id=t.volunteer_id WHERE t.id=%s""", (tid,), True)
    if not t:
        abort(404)
    can_edit = bool(g.user) and (g.user["role"] in STAFF or g.user["id"] == t["volunteer_id"])
    if request.method == "POST":
        if not can_edit:
            abort(403)
        f = request.form
        if f["status"] not in STATUSES:
            abort(400)
        height = int(f["height_cm"]) if f["height_cm"].isdecimal() else None
        query("UPDATE trees SET status=%s WHERE id=%s", (f["status"], tid))
        uid = query("INSERT INTO updates(tree_id,user_id,status,height_cm,note) VALUES(%s,%s,%s,%s,%s)",
              (tid, g.user["id"], f["status"], height, f["note"][:255]))
        more.save_monitoring(query, uid, tid)
        return redirect(url_for("tree", tid=tid))
    history = query("SELECT u.*, p.filename FROM updates u LEFT JOIN photos p ON p.update_id=u.id WHERE u.tree_id=%s ORDER BY u.id DESC", (tid,))
    return render_template("tree.html", t=t, history=history, can_edit=can_edit, statuses=STATUSES)

@app.route("/qr/<int:tid>.png")
def qr(tid):
    base = os.getenv("BASE_URL", request.host_url).rstrip("/")
    buf = io.BytesIO()
    qrcode.make(base + url_for("tree", tid=tid)).save(buf, "PNG")
    buf.seek(0)
    return send_file(buf, mimetype="image/png")

@app.route("/users", methods=["GET", "POST"])
@login_required("admin")
def users():
    if request.method == "POST":
        uid, role = int(request.form["id"]), request.form["role"]
        if uid != g.user["id"] and role in ("admin", "coordinator", "volunteer"):
            query("UPDATE users SET role=%s WHERE id=%s", (role, uid))
        return redirect(url_for("users"))
    return render_template("users.html", rows=query("SELECT * FROM users ORDER BY name"))

features.register(app, query, login_required)
plus.register(app, query, login_required)
more.register(app, query, login_required)

@app.cli.command("init-db")
def init_db():
    with open(os.path.join(app.root_path, "schema.sql")) as f:
        for statement in f.read().split(";"):
            if statement.strip():
                query(statement)
    more.migrate(query)
    fresh = not query("SELECT id FROM users LIMIT 1", one=True)
    email, password = os.getenv("ADMIN_EMAIL", "").strip().lower(), os.getenv("ADMIN_PASSWORD", "")
    if email and len(password) >= 8 and not query("SELECT id FROM users WHERE email=%s", (email,), True):
        query("INSERT INTO users(name,email,password,role) VALUES('Administrator',%s,%s,'admin')",
              (email, generate_password_hash(password)))
        print("Admin account created.")
    if not fresh or os.getenv("SEED_DEMO", "1") == "0":
        return print("Database ready (demo data not added).")
    ids = [query("INSERT INTO users(name,email,password,role) VALUES(%s,%s,%s,%s)",
           (f"Sample {r}", f"{r}@demo.local", generate_password_hash("demo1234"), r))
           for r in ("admin", "coordinator", "volunteer")]
    loc = query("""INSERT INTO locations(name,description,lat,lng,area_sqm,soil_notes)
        VALUES('Sample: College East Ground','Sample data',12.9716,77.5946,2000,'Red soil')""")
    for i, species in enumerate(["Neem", "Peepal", "Honge", "Jamun", "Neem", "Tamarind"]):
        status = STATUSES[[0, 0, 0, 1, 4, 5][i]]
        tid = query("""INSERT INTO trees(species,location_id,planted_on,volunteer_id,status)
            VALUES(%s,%s,'2026-08-15',%s,%s)""", (species, loc, ids[2], status))
        query("INSERT INTO updates(tree_id,user_id,status,note) VALUES(%s,%s,%s,'Sample check')",
              (tid, ids[2], status))
    print("Ready. Demo password: demo1234")
