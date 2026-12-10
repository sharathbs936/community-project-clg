# GreenTrack: Smart Afforestation Management System

Engineering semester project for planning plantations, tracking trees and monitoring survival.
Built with Flask, SQLite, Bootstrap 5, Leaflet, Chart.js and ReportLab.

## Features
- Roles: admin, coordinator, volunteer
- Locations with map, tree registration and QR codes
- Health monitoring with photos, layout planner and gallery
- Maintenance tasks, notifications, analytics, PDF and CSV reports

## Run locally (Python 3.10+)
```
pip install -r requirements.txt
flask --app app init-db
flask --app app run
```
Open http://127.0.0.1:5000

## Demo logins (local demonstration only)
admin@demo.local, coordinator@demo.local, volunteer@demo.local. Password: demo1234

## QR scanning from a phone
Set `BASE_URL=http://YOUR-PC-IP:5000` and run with `--host 0.0.0.0` on a trusted Wi-Fi.
The in-app camera scanner works only on localhost or HTTPS; use the phone camera app otherwise.

## Tests
`python test_smoke.py` (uses a temporary database)

## Before deploying online
Set a permanent `SECRET_KEY`, replace the demo accounts and keep the database and `static/uploads` on persistent storage.

## Deploy on Render (free)
1. Push this repository to GitHub.
2. In Render choose New, then Blueprint, and select the repository. `render.yaml` sets everything up.
3. When asked, enter `ADMIN_EMAIL` and `ADMIN_PASSWORD` (8+ characters). This creates your admin login; demo accounts are not added.
4. Open the URL Render gives you and log in.

Free Render services have temporary storage: the database and photos reset when the service restarts or redeploys. For a lasting site, add a paid persistent disk and set `DB_PATH=/var/data/greentrack.db`, or use PythonAnywhere.
For a throwaway demo with sample data, set `SEED_DEMO=1` before the first start.

## Deploy on PythonAnywhere (free, keeps data)
1. Upload or `git clone` the project, open a Bash console in it, then `pip install --user -r requirements.txt`.
2. Run `ADMIN_EMAIL=you@example.com ADMIN_PASSWORD=choose-a-password SEED_DEMO=0 flask --app app init-db`.
3. Web tab: add a Flask app (manual configuration), set the WSGI file to `from app import app as application` with your project folder on `sys.path`, and add environment variable `SECRET_KEY` (a long random string). Reload.
