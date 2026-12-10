import os, tempfile
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
from app import app
assert app.test_cli_runner().invoke(args=["init-db"]).exit_code == 0
c = app.test_client(); c.get("/login")
with c.session_transaction() as s: token = s["csrf"]
c.post("/login", data=dict(csrf=token, action="login", email="admin@demo.local", password="demo1234", name=""))
c.get("/")
with c.session_transaction() as s: token = s["csrf"]
c.post("/tasks", data=dict(csrf=token, kind="Watering", location_id=1, volunteer_id=3, due="2026-01-01", priority="High"))
c.post("/tree/1", data=dict(csrf=token, status="Damaged", height_cm="40", note="x"))
for p in ["/", "/locations", "/trees", "/tree/1", "/qr/1.png", "/tasks", "/scan", "/reports", "/full-report.pdf", "/export/Maintenance.csv", "/users"]:
    assert c.get(p).status_code == 200, p
assert b"Overdue" in c.get("/tasks").data
print("All smoke tests passed")
import io
r = c.post("/layout?location=1", data=dict(csrf=token, tree_id=1, x="20", y="30")); assert r.status_code == 302
r = c.post("/gallery?tree=1", data={"csrf": token, "photo": (io.BytesIO(b"\x89PNG\r\n\x1a\n0"), "a.png")}); assert r.status_code == 302
for p in ["/", "/locations", "/tree/1", "/layout", "/gallery", "/gallery?tree=1", "/analytics", "/location/1", "/about"]:
    assert c.get(p).status_code == 200, p
assert b'data-id="1"' in c.get("/layout").data
print("New feature tests passed")
for p in ["/volunteers", "/notifications", "/profile"]:
    assert c.get(p).status_code == 200, p
assert c.post("/volunteers", data=dict(csrf=token, user_id=3, location_id=1)).status_code == 302
assert c.post("/trees", data=dict(csrf=token, species="Neem", location_id=1, planted_on="2026-11-01", volunteer_id=3, initial_condition="Healthy")).status_code == 302
assert c.get("/tree/7").status_code == 200
c.get("/login"); c.post("/logout", data=dict(csrf=token)); c.get("/login")
with c.session_transaction() as s: token = s["csrf"]
c.post("/login", data=dict(csrf=token, action="login", email="volunteer@demo.local", password="demo1234", name=""))
for p in ["/", "/notifications", "/profile", "/tasks", "/trees"]:
    assert c.get(p).status_code == 200, p
assert c.get("/reports").status_code == 403
print("Volunteer and report tests passed")
