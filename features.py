"""Maintenance tasks, QR scanner and reports."""
import more
from datetime import date
from flask import g, request, redirect, url_for, render_template, flash, abort

KINDS = ["Watering", "Fertilizing", "Weed removal", "Soil maintenance", "Tree inspection"]

def register(app, query, login_required):
    @app.route("/tasks", methods=["GET", "POST"])
    @login_required()
    def tasks():
        admin = g.user["role"] != "volunteer"
        if request.method == "POST":
            f = request.form
            if "id" in f:  # status change: staff, or the assigned volunteer
                t = query("SELECT * FROM tasks WHERE id=%s", (f["id"],), True)
                if not t or not (admin or t["volunteer_id"] == g.user["id"]):
                    abort(403)
                if f["status"] not in ("Pending", "Done"):
                    abort(400)
                query("UPDATE tasks SET status=%s WHERE id=%s", (f["status"], t["id"]))
            else:
                if not admin:
                    abort(403)
                loc = query("SELECT id FROM locations WHERE id=%s", (f["location_id"],), True)
                vol = query("SELECT id FROM users WHERE id=%s", (f["volunteer_id"],), True)
                try:
                    due = date.fromisoformat(f["due"]).isoformat()
                except ValueError:
                    due = None
                if loc and vol and due and f["kind"] in KINDS and f["priority"] in ("Low", "Medium", "High"):
                    query("INSERT INTO tasks(kind,location_id,volunteer_id,due,priority) VALUES(%s,%s,%s,%s,%s)",
                          (f["kind"], loc["id"], vol["id"], due, f["priority"]))
                    more.notify(query, vol["id"], f"New task: {f['kind']}, due {due}.")
                else:
                    flash("Fill in every task field.")
            return redirect(url_for("tasks"))
        rows = query("""SELECT t.*, l.name location, u.name volunteer FROM tasks t
            JOIN locations l ON l.id=t.location_id JOIN users u ON u.id=t.volunteer_id
            WHERE %s OR t.volunteer_id=%s ORDER BY t.status DESC, t.due""", (admin, g.user["id"]))
        return render_template("tasks.html", rows=rows, admin=admin, kinds=KINDS, today=date.today().isoformat(),
            locations=query("SELECT * FROM locations"), users=query("SELECT id,name FROM users"))

    @app.route("/scan")
    @login_required()
    def scan():
        code = request.args.get("code", "").upper().removeprefix("GT-")
        if code:
            if code.isdecimal() and len(code) < 10:
                return redirect(url_for("tree", tid=int(code)))
            flash("Enter an ID such as GT-00001.")
        return render_template("scan.html")
