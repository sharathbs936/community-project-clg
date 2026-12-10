"""Layout planner, photos, analytics, location editing and project info."""
import os, uuid
from datetime import date
import more
from flask import g, request, redirect, url_for, render_template, flash, abort

def register(app, query, login_required):
    app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
    folder = os.path.join(app.static_folder, "uploads")
    staff = ("admin", "coordinator")

    @app.context_processor
    def reminders():
        if not g.get("user"):
            return {}
        row = query("""SELECT COUNT(*) n FROM tasks WHERE status!='Done' AND due<%s AND (%s OR volunteer_id=%s)""",
                    (date.today().isoformat(), g.user["role"] in staff, g.user["id"]), True)
        return {"overdue": row["n"]}

    @app.route("/layout", methods=["GET", "POST"])
    @login_required()
    def planner():
        places = query("SELECT * FROM locations ORDER BY name")
        lid = request.args.get("location", places[0]["id"] if places else 0, type=int)
        if request.method == "POST":
            if g.user["role"] not in staff:
                abort(403)
            f = request.form
            t = query("SELECT id FROM trees WHERE id=%s AND location_id=%s", (f["tree_id"], lid), True)
            if not t:
                abort(400)
            if "remove" in f:
                query("DELETE FROM layout_points WHERE tree_id=%s", (t["id"],))
            else:
                x, y = f.get("x", -1, type=float), f.get("y", -1, type=float)
                if 0 <= x <= 100 and 0 <= y <= 100:
                    query("DELETE FROM layout_points WHERE tree_id=%s", (t["id"],))
                    query("INSERT INTO layout_points(tree_id,x,y) VALUES(%s,%s,%s)", (t["id"], x, y))
            return redirect(url_for("planner", location=lid))
        trees = query("""SELECT t.id, t.species, t.status, p.x, p.y FROM trees t
            LEFT JOIN layout_points p ON p.tree_id=t.id WHERE t.location_id=%s""", (lid,))
        return render_template("layout.html", places=places, lid=lid, trees=trees, edit=g.user["role"] in staff)

    @app.route("/gallery", methods=["GET", "POST"])
    @login_required()
    def gallery():
        tid = request.args.get("tree", type=int)
        own = g.user["role"] not in staff
        if request.method == "POST":
            t = query("SELECT * FROM trees WHERE id=%s", (tid,), True)
            if not t or (own and t["volunteer_id"] != g.user["id"]):
                abort(403)
            file = request.files.get("photo")
            head = file.read(8) if file else b""
            ext = "jpg" if head.startswith(b"\xff\xd8\xff") else "png" if head == b"\x89PNG\r\n\x1a\n" else None
            if ext:
                file.seek(0)
                os.makedirs(folder, exist_ok=True)
                name = f"{uuid.uuid4().hex}.{ext}"
                file.save(os.path.join(folder, name))
                query("INSERT INTO photos(tree_id,filename) VALUES(%s,%s)", (tid, name))
            else:
                flash("Choose a JPG or PNG photo under 5 MB.")
            return redirect(url_for("gallery", tree=tid))
        photos = query("""SELECT p.* FROM photos p JOIN trees t ON t.id=p.tree_id
            WHERE (%s IS NULL OR t.id=%s) AND (%s OR t.volunteer_id=%s) ORDER BY p.id""",
            (tid, tid, not own, g.user["id"]))
        return render_template("gallery.html", photos=photos, tid=tid)

    @app.route("/analytics")
    @login_required(*staff)
    def analytics():
        def chart(title, sql, kind="bar"):
            rows = query(sql)
            return dict(title=title, type=kind, labels=[r[0] for r in rows], values=[r[1] for r in rows])
        return render_template("analytics.html", charts=[
            chart("Tree condition", "SELECT status, COUNT(*) FROM trees GROUP BY status", "doughnut"),
            chart("Survival % by location", """SELECT l.name, ROUND(100.0*SUM(t.status NOT IN ('Dead','Unverified'))/COUNT(*),1)
                FROM trees t JOIN locations l ON l.id=t.location_id GROUP BY l.id"""),
            chart("Average recorded height (cm) by month", """SELECT substr(COALESCE(observed_on,created),1,7), ROUND(AVG(height_cm),1)
                FROM updates WHERE height_cm IS NOT NULL GROUP BY 1 ORDER BY 1""", "line"),
            chart("Trees planted by month", "SELECT substr(planted_on,1,7), COUNT(*) FROM trees GROUP BY 1 ORDER BY 1"),
            chart("Tree updates by volunteer", """SELECT u.name, COUNT(*) FROM updates p
                JOIN users u ON u.id=p.user_id GROUP BY u.id"""),
            chart("Maintenance tasks", "SELECT status, COUNT(*) FROM tasks GROUP BY status", "doughnut")])

    @app.route("/location/<int:lid>", methods=["GET", "POST"])
    @login_required(*staff)
    def edit_location(lid):
        row = query("SELECT * FROM locations WHERE id=%s", (lid,), True) or abort(404)
        if request.method == "POST":
            f = request.form
            if "delete" in f:
                used = query("""SELECT (SELECT COUNT(*) FROM trees WHERE location_id=%s)
                    + (SELECT COUNT(*) FROM tasks WHERE location_id=%s) n""", (lid, lid), True)["n"]
                if used:
                    flash("This location has trees or tasks, so it can’t be deleted.")
                else:
                    query("DELETE FROM locations WHERE id=%s", (lid,))
            else:
                area = f.get("area_sqm", 0, type=int)
                if not f["name"].strip() or area <= 0:
                    flash("Enter a name and a positive area.")
                    return redirect(url_for("edit_location", lid=lid))
                query("UPDATE locations SET name=%s, description=%s, area_sqm=%s, soil_notes=%s WHERE id=%s",
                      (f["name"].strip(), f["description"], area, f["soil_notes"], lid))
                more.save_location(query, lid, f)
            return redirect(url_for("locations"))
        return render_template("location_edit.html", r=row)

    @app.route("/about")
    def about():
        return render_template("about.html")
