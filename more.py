"""Volunteers, notifications, profile, extra record fields and detailed reports."""
import csv, io, os, uuid
from datetime import date
from xml.sax.saxutils import escape
from flask import g, request, redirect, url_for, render_template, flash, abort, send_file, current_app
from werkzeug.security import generate_password_hash, check_password_hash
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table

NEW_COLUMNS = {"locations": ["address", "soil_type", "planted_on"],
    "trees": ["lat", "lng", "initial_condition", "remarks"], "updates": ["observed_on"], "photos": ["update_id"]}
REPORTS = {
 "Plantation sites": (["Name", "Address", "Soil", "Area m2", "Date"],
    "SELECT name,address,soil_type,area_sqm,planted_on FROM locations"),
 "Tree health": (["Condition", "Trees"], "SELECT status,COUNT(*) FROM trees GROUP BY status"),
 "Survival rate": (["Location", "Trees", "Living", "Survival %"],
    """SELECT l.name,COUNT(*),SUM(t.status NOT IN ('Dead','Unverified')),
    ROUND(100.0*SUM(t.status NOT IN ('Dead','Unverified'))/COUNT(*),1)
    FROM trees t JOIN locations l ON l.id=t.location_id GROUP BY l.id"""),
 "Volunteer activity": (["Volunteer", "Trees", "Updates", "Tasks done"],
    """SELECT name,(SELECT COUNT(*) FROM trees WHERE volunteer_id=u.id),
    (SELECT COUNT(*) FROM updates WHERE user_id=u.id),
    (SELECT COUNT(*) FROM tasks WHERE volunteer_id=u.id AND status='Done') FROM users u WHERE role='volunteer'"""),
 "Maintenance": (["Task", "Due", "Priority", "Status"], "SELECT kind,due,priority,status FROM tasks ORDER BY due")}

def migrate(query):
    for table, columns in NEW_COLUMNS.items():
        have = [r["name"] for r in query(f"SELECT name FROM pragma_table_info('{table}')")]
        for c in columns:
            if c not in have:
                query(f"ALTER TABLE {table} ADD COLUMN {c}")
    query("""CREATE TABLE IF NOT EXISTS volunteers(user_id INTEGER PRIMARY KEY REFERENCES users(id),
        phone TEXT, location_id INT REFERENCES locations(id) ON DELETE SET NULL)""")
    query("""CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY, user_id INT NOT NULL REFERENCES users(id),
        message TEXT NOT NULL, is_read INT NOT NULL DEFAULT 0, created TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")

def notify(query, uid, message):
    query("INSERT INTO notifications(user_id,message) VALUES(%s,%s)", (uid, message))

def save_location(query, lid, f):
    query("UPDATE locations SET address=%s, soil_type=%s, planted_on=%s WHERE id=%s",
          (f.get("address", ""), f.get("soil_type", ""), f.get("planted_on"), lid))

def save_tree(query, tid, f):
    lat, lng = f.get("lat", type=float), f.get("lng", type=float)
    if lat is None or lng is None or not (-90 <= lat <= 90 and -180 <= lng <= 180):
        lat = lng = None
    query("UPDATE trees SET lat=%s, lng=%s, initial_condition=%s, remarks=%s WHERE id=%s",
          (lat, lng, f.get("initial_condition"), f.get("remarks", "")[:255], tid))

def save_monitoring(query, update_id, tid):
    try:
        day = min(date.fromisoformat(request.form.get("observed_on", "")), date.today())
    except ValueError:
        day = date.today()
    query("UPDATE updates SET observed_on=%s WHERE id=%s", (day.isoformat(), update_id))
    file = request.files.get("photo")
    if not file or not file.filename:
        return
    head = file.read(8)
    ext = "jpg" if head.startswith(b"\xff\xd8\xff") else "png" if head == b"\x89PNG\r\n\x1a\n" else None
    if not ext:
        return flash("Update saved. The photo was skipped because it isn’t a JPG or PNG.")
    file.seek(0)
    folder = os.path.join(current_app.static_folder, "uploads")
    os.makedirs(folder, exist_ok=True)
    name = f"{uuid.uuid4().hex}.{ext}"
    file.save(os.path.join(folder, name))
    query("INSERT INTO photos(tree_id,filename,update_id) VALUES(%s,%s,%s)", (tid, name, update_id))

def volunteer_home(query):
    me = g.user["id"]
    return render_template("home.html",
        site=query("SELECT l.* FROM volunteers v JOIN locations l ON l.id=v.location_id WHERE v.user_id=%s", (me,), True),
        trees=query("SELECT * FROM trees WHERE volunteer_id=%s", (me,)),
        tasks=query("SELECT * FROM tasks WHERE volunteer_id=%s AND status!='Done' ORDER BY due", (me,)))

def register(app, query, login_required):
    @app.context_processor
    def unread():
        if not g.get("user"):
            return {}
        return {"unread": query("SELECT COUNT(*) n FROM notifications WHERE user_id=%s AND is_read=0", (g.user["id"],), True)["n"]}

    @app.route("/volunteers", methods=["GET", "POST"])
    @login_required("admin", "coordinator")
    def volunteers():
        if request.method == "POST":
            u = query("SELECT id FROM users WHERE id=%s AND role='volunteer'", (request.form["user_id"],), True)
            loc = query("SELECT * FROM locations WHERE id=%s", (request.form["location_id"],), True)
            if not u:
                abort(400)
            query("""INSERT INTO volunteers(user_id,location_id) VALUES(%s,%s)
                ON CONFLICT(user_id) DO UPDATE SET location_id=excluded.location_id""", (u["id"], loc["id"] if loc else None))
            if loc:
                notify(query, u["id"], f"You were assigned to {loc['name']}.")
            return redirect(url_for("volunteers"))
        rows = query("""SELECT u.id,u.name,u.email,v.phone,v.location_id,
            (SELECT COUNT(*) FROM updates WHERE user_id=u.id) updates,
            (SELECT COUNT(*) FROM tasks WHERE volunteer_id=u.id AND status='Done') done
            FROM users u LEFT JOIN volunteers v ON v.user_id=u.id WHERE u.role='volunteer'""")
        return render_template("volunteers.html", rows=rows, locations=query("SELECT * FROM locations"))

    @app.route("/notifications", methods=["GET", "POST"])
    @login_required()
    def notifications():
        if request.method == "POST":
            query("UPDATE notifications SET is_read=1 WHERE user_id=%s", (g.user["id"],))
            return redirect(url_for("notifications"))
        return render_template("notifications.html",
            rows=query("SELECT * FROM notifications WHERE user_id=%s ORDER BY id DESC", (g.user["id"],)))

    @app.route("/profile", methods=["GET", "POST"])
    @login_required()
    def profile():
        me = g.user["id"]
        if request.method == "POST":
            f = request.form
            new = f["new_password"]
            if not f["name"].strip() or (new and (len(new) < 8 or not check_password_hash(g.user["password"], f["password"]))):
                flash("Not saved. Check your name, current password and a new password of 8+ characters.")
            else:
                query("UPDATE users SET name=%s WHERE id=%s", (f["name"].strip(), me))
                query("""INSERT INTO volunteers(user_id,phone) VALUES(%s,%s)
                    ON CONFLICT(user_id) DO UPDATE SET phone=excluded.phone""", (me, f["phone"][:20]))
                if new:
                    query("UPDATE users SET password=%s WHERE id=%s", (generate_password_hash(new), me))
                flash("Profile saved.")
            return redirect(url_for("profile"))
        v = query("SELECT phone FROM volunteers WHERE user_id=%s", (me,), True)
        return render_template("profile.html", phone=v["phone"] if v and v["phone"] else "")

    def rows_for(name):
        head, sql = REPORTS[name]
        return [head] + [["" if v is None else v for v in r] for r in query(sql)]

    @app.route("/reports")
    @login_required("admin", "coordinator")
    def reports():
        return render_template("reports.html", reports={n: rows_for(n) for n in REPORTS})

    @app.route("/export/<name>.csv")
    @login_required("admin", "coordinator")
    def export_csv(name):
        if name not in REPORTS:
            abort(404)
        out = io.StringIO()
        csv.writer(out).writerows([["'" + v if str(v)[:1] in ("=", "+", "-", "@") else v for v in r] for r in rows_for(name)])
        return send_file(io.BytesIO(out.getvalue().encode("utf-8-sig")), as_attachment=True, download_name=f"{name}.csv")

    @app.route("/full-report.pdf")
    @login_required("admin", "coordinator")
    def full_pdf():
        s = getSampleStyleSheet()
        story = [Paragraph("GreenTrack: Smart Afforestation Management System", s["Title"]),
            Paragraph(f"Plantation planning, tree tracking and survival monitoring. Generated on {date.today()}. "
                      "Survival = living / all planted trees. Unverified trees are not counted as living. "
                      "Includes demonstration data if it has not been removed.", s["Normal"])]
        total = query("SELECT COUNT(*) n, COALESCE(SUM(status NOT IN ('Dead','Unverified')),0) a FROM trees", one=True)
        rate = round(100 * total["a"] / total["n"], 1) if total["n"] else 0
        story.append(Paragraph(f"Trees planted: {total['n']}. Living: {total['a']}. Overall survival: {rate}%.", s["Heading3"]))
        for name in REPORTS:
            data = [[Paragraph(escape(str(v)), s["BodyText"]) for v in r] for r in rows_for(name)]
            story += [Paragraph(name, s["Heading2"]), Table(data, repeatRows=1,
                style=[("GRID", (0, 0), (-1, -1), .5, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#cfe3c3"))])]
        buf = io.BytesIO()
        SimpleDocTemplate(buf).build(story)
        buf.seek(0)
        return send_file(buf, as_attachment=True, download_name="greentrack-report.pdf")
