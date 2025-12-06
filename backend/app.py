#!/usr/bin/env python3
# app.py - Flask backend for UniTalent frontend
# Place this file in the `backend/` folder.
# Expects DB at backend/hhData/vacancies.db and frontend at ../frontend/

from flask import Flask, request, jsonify, Response, send_from_directory, abort
from flask_cors import CORS
from pathlib import Path
import sqlite3
from io import StringIO
import csv
import math
import os
from typing import Tuple, List

# ---------- Paths / config ----------
BASE_DIR = Path(__file__).parent.resolve()          # backend/
DB_PATH = BASE_DIR / "hhData" / "vacancies.db"      # backend/hhData/vacancies.db
FRONTEND_DIR = BASE_DIR.parent.resolve() / "frontend"  # project_root/frontend

DEFAULT_PER_PAGE = 10
MAX_PER_PAGE = 200

# ---------- App ----------
app = Flask(__name__, static_folder=None)
CORS(app)  # enable cross-origin requests (adjust in prod)

# ---------- Helpers ----------
def get_db_connection():
    if not DB_PATH.exists():
        raise FileNotFoundError(f"Database not found at {DB_PATH}")
    con = sqlite3.connect(str(DB_PATH))
    con.row_factory = sqlite3.Row
    return con

def build_where_clause(params: dict, args: dict) -> Tuple[str, List]:
    """
    Build SQL WHERE clause and parameter values.
    - params: map of request param name -> column name (e.g. {"job": "job_keyword"})
    - args: request.args
    ALWAYS includes student_friendly = 1
    """
    where_clauses = ["student_friendly = 1"]
    values = []

    for qname, col in params.items():
        v = args.get(qname)
        if v:
            where_clauses.append(f"{col} LIKE ?")
            values.append(f"%{v}%")

    where_sql = "WHERE " + " AND ".join(where_clauses) if where_clauses else ""
    return where_sql, values

def safe_int(v, default=1, minimum=None, maximum=None):
    try:
        i = int(v)
    except Exception:
        return default
    if minimum is not None and i < minimum:
        i = minimum
    if maximum is not None and i > maximum:
        i = maximum
    return i

# ---------- Routes ----------
@app.route("/", defaults={"path": "jobs.html"})
@app.route("/<path:path>")
def frontend(path):
    """
    Serve files from the frontend/ directory.
    Example:
      /jobs.html
      /jobsHH.html
      /css/app.css
    """
    # Prevent path traversal
    safe_path = Path(path)
    if ".." in safe_path.parts:
        abort(400)
    target = FRONTEND_DIR / safe_path
    if not target.exists():
        # If file not found, try serving index (jobs.html) for SPA-like behavior
        fallback = FRONTEND_DIR / "jobs.html"
        if fallback.exists():
            return send_from_directory(str(FRONTEND_DIR), "jobs.html")
        else:
            abort(404, description="File not found")
    return send_from_directory(str(FRONTEND_DIR), path)

@app.route("/api/jobs")
def api_jobs():
    """
    GET /api/jobs
    Query params:
      - page (int, 1-based)
      - per_page (int)
      - job (job_keyword LIKE %job%)
      - city (city LIKE %city%)
      - q (search title OR employer LIKE %q%)
    Always returns only student_friendly = 1 rows.
    Response JSON:
      {
        "page": int,
        "per_page": int,
        "total": int,
        "total_pages": int,
        "hhData": [ ... rows ... ]
      }
    """
    # paging
    page = safe_int(request.args.get("page", 1), default=1, minimum=1)
    per_page = safe_int(request.args.get("per_page", DEFAULT_PER_PAGE), default=DEFAULT_PER_PAGE, minimum=1, maximum=MAX_PER_PAGE)
    offset = (page - 1) * per_page

    # build filters
    filter_map = {"job": "job_keyword", "city": "city"}
    where_sql, values = build_where_clause(filter_map, request.args)

    # free text search across title and employer
    q = request.args.get("q")
    if q:
        if where_sql:
            where_sql = where_sql + " AND (title LIKE ? OR employer LIKE ?)"
        else:
            where_sql = "WHERE (title LIKE ? OR employer LIKE ?)"
        values.extend([f"%{q}%", f"%{q}%"])

    try:
        con = get_db_connection()
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 500

    cur = con.cursor()

    # total count (single clean pass)
    count_sql = f"SELECT COUNT(*) as cnt FROM vacancies {where_sql}"
    cur.execute(count_sql, tuple(values))
    row = cur.fetchone()
    total = row["cnt"] if row is not None else 0

    # fetch records (page)
    sql = f"""
        SELECT id, url, title, employer, city, publish_date, salary, requirements, responsibilities, job_keyword
        FROM vacancies
        {where_sql}
        ORDER BY publish_date DESC, id DESC
        LIMIT ? OFFSET ?
    """
    params = tuple(values) + (per_page, offset)
    cur.execute(sql, params)
    rows = [dict(r) for r in cur.fetchall()]
    con.close()

    total_pages = max(1, math.ceil(total / per_page)) if total >= 0 else 1

    return jsonify({
        "page": page,
        "per_page": per_page,
        "total": total,
        "total_pages": total_pages,
        "hhData": rows
    })

@app.route("/download.csv")
def download_csv():
    """
    Download matching rows as CSV. Uses same filters as /api/jobs (except pagination).
    """
    filter_map = {"job": "job_keyword", "city": "city"}
    where_sql, values = build_where_clause(filter_map, request.args)

    q = request.args.get("q")
    if q:
        if where_sql:
            where_sql = where_sql + " AND (title LIKE ? OR employer LIKE ?)"
        else:
            where_sql = "WHERE (title LIKE ? OR employer LIKE ?)"
        values.extend([f"%{q}%", f"%{q}%"])

    try:
        con = get_db_connection()
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 500

    cur = con.cursor()
    sql = f"""
        SELECT title, employer, city, publish_date, salary, requirements, responsibilities, url, job_keyword
        FROM vacancies
        {where_sql}
        ORDER BY publish_date DESC, id DESC
    """
    cur.execute(sql, tuple(values))

    sio = StringIO()
    writer = csv.writer(sio)
    writer.writerow(['title','employer','city','publish_date','salary','requirements','responsibilities','url','job_keyword'])
    for r in cur.fetchall():
        writer.writerow(r)
    con.close()

    output = sio.getvalue()
    return Response(output, mimetype="text/csv",
                    headers={"Content-Disposition":"attachment;filename=jobs_export.csv"})

# ---------- Run ----------
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    # For dev: use 0.0.0.0 so local network devices can access; for production use proper server (gunicorn)
    app.run(host="0.0.0.0", port=port, debug=True)
