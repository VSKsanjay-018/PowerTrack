from flask import Flask, render_template, request, redirect, session
import sqlite3
import os
from functools import wraps
from datetime import datetime
from translations import translations

app = Flask(__name__)

app.secret_key = "powertrack_secret_key_2026"
def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):

        if not session.get('admin_logged_in'):
            return redirect('/login')

        return f(*args, **kwargs)

    return decorated_function

# Database connection
def get_db():
    conn = sqlite3.connect("powertrack.db")
    conn.row_factory = sqlite3.Row
    return conn

# Language selection
@app.route('/set-language/<language>')
def set_language(language):

    supported_languages = ['en', 'kn', 'hi']

    if language in supported_languages:
        session['language'] = language

    return redirect(request.referrer or '/')

# Make translations available in all HTML pages
@app.context_processor
def inject_translations():
    language = session.get('language', 'en')

    return {
        't': translations.get(language, translations['en'])
    }

# Create database table
def create_table():

    conn = get_db()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            locality TEXT NOT NULL,
            street TEXT NOT NULL,
            description TEXT NOT NULL,
            status TEXT DEFAULT 'Reported',
            created_at TEXT,
            latitude REAL,
            longitude REAL,
            department_ref TEXT,
            department_status TEXT DEFAULT 'Not Forwarded',
            forwarded_at TEXT,
            assigned_technician TEXT,
            resolution_details TEXT
        )
    """)

    # Check existing database columns
    columns = [
        row['name']
        for row in conn.execute(
            "PRAGMA table_info(reports)"
        ).fetchall()
    ]

    # Add missing columns without deleting existing data
    new_columns = {
        'latitude': 'REAL',
        'longitude': 'REAL',
        'department_ref': 'TEXT',
        'department_status': "TEXT DEFAULT 'Not Forwarded'",
        'forwarded_at': 'TEXT',
        'assigned_technician': 'TEXT',
        'resolution_details': 'TEXT'
    }

    for column, data_type in new_columns.items():

        if column not in columns:
            conn.execute(
                f"ALTER TABLE reports ADD COLUMN {column} {data_type}"
            )

    conn.commit()
    conn.close()

# Dashboard
@app.route('/')
def home():

    conn = get_db()

    total = conn.execute(
        "SELECT COUNT(*) FROM reports"
    ).fetchone()[0]

    active = conn.execute(
        "SELECT COUNT(*) FROM reports WHERE status != 'Resolved'"
    ).fetchone()[0]

    resolved = conn.execute(
        "SELECT COUNT(*) FROM reports WHERE status = 'Resolved'"
    ).fetchone()[0]

    reports = conn.execute(
        "SELECT * FROM reports ORDER BY id DESC LIMIT 5"
    ).fetchall()

    conn.close()

    return render_template(
        'dashboard.html',
        total=total,
        active=active,
        resolved=resolved,
        reports=reports
    )


@app.route('/report', methods=['GET', 'POST'])
def report():

    if request.method == 'POST':

        name = request.form['name']
        locality = request.form['locality']
        street = request.form['street']
        description = request.form['description']

        latitude = float(request.form['latitude'])
        longitude = float(request.form['longitude'])

        conn = get_db()

        conn.execute("""
            INSERT INTO reports
            (name, locality, street, description,
             created_at, latitude, longitude)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            name,
            locality,
            street,
            description,
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            latitude,
            longitude
        ))

        conn.commit()
        conn.close()

        return """
        <h2>Report Submitted Successfully!</h2>
        <p>Your outage location has been recorded.</p>
        <a href="/">Go to Dashboard</a>
        """

    return render_template('report.html')

@app.route('/update/<int:id>', methods=['POST'])
@admin_required
def update(id):

    status = request.form.get('status')

    print("Report ID:", id)
    print("New Status:", status)

    conn = get_db()

    conn.execute(
        "UPDATE reports SET status = ? WHERE id = ?",
        (status, id)
    )

    conn.commit()

    # Verify database update
    updated = conn.execute(
        "SELECT status FROM reports WHERE id = ?",
        (id,)
    ).fetchone()

    print("Updated Database Status:", updated['status'])

    conn.close()

    return redirect('/admin')

@app.route('/forward-to-department/<int:id>', methods=['POST'])
@admin_required
def forward_to_department(id):

    conn = get_db()

    # Check whether complaint exists
    report = conn.execute(
        "SELECT * FROM reports WHERE id = ?", (id,)
    ).fetchone()

    if report is None:
        conn.close()
        return "Complaint not found", 404

    # Prevent forwarding the same complaint twice
    if report['department_ref']:
        conn.close()
        return redirect('/admin')

    # Generate department reference ID
    department_ref = f"BESCOM-PT-{id:04d}"

    # Get current date and time
    forwarded_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Update database
    conn.execute("""
        UPDATE reports
        SET department_ref = ?,
            department_status = ?,
            forwarded_at = ?
        WHERE id = ?
    """, (
        department_ref,
        'Submitted',
        forwarded_at,
        id
    ))

    conn.commit()
    conn.close()

    return redirect('/admin')
@app.route('/update-department-status/<int:id>', methods=['POST'])
@admin_required
def update_department_status(id):

    department_status = request.form['department_status']
    assigned_technician = request.form.get('assigned_technician', '')
    resolution_details = request.form.get('resolution_details', '')

    # Allowed department statuses
    allowed_statuses = [
        'Submitted',
        'Assigned',
        'Technician Dispatched',
        'Resolved'
    ]

    if department_status not in allowed_statuses:
        return "Invalid department status", 400

    conn = get_db()

    conn.execute("""
        UPDATE reports
        SET department_status = ?,
            assigned_technician = ?,
            resolution_details = ?
        WHERE id = ?
        AND department_ref IS NOT NULL
    """, (
        department_status,
        assigned_technician,
        resolution_details,
        id
    ))

    conn.commit()
    conn.close()

    return redirect('/admin')

@app.route('/admin')
@admin_required
def admin():

    conn = get_db()

    reports = conn.execute(
        "SELECT * FROM reports ORDER BY id DESC"
    ).fetchall()

    conn.close()

    return render_template(
        'admin.html',
        reports=reports
    )

@app.route('/admin/map')
@admin_required
def outage_map():

    conn = get_db()

    reports = conn.execute("""
        SELECT *
        FROM reports
        WHERE status != 'Resolved'
        AND latitude IS NOT NULL
        AND longitude IS NOT NULL
    """).fetchall()

    reports = [dict(r) for r in reports]

    conn.close()

    return render_template(
        'map.html',
        reports=reports
    )

@app.route('/tracking')
def tracking():

    complaint_id = request.args.get('complaint_id', '').strip()

    conn = get_db()

    reports = []

    if complaint_id:
        reports = conn.execute(
            "SELECT * FROM reports WHERE id = ?",
            (complaint_id,)
        ).fetchall()

    conn.close()

    return render_template(
        'tracking.html',
        reports=reports,
        complaint_id=complaint_id
    )
@app.route('/login', methods=['GET', 'POST'])
def login():

    if request.method == 'POST':

        username = request.form.get('username')
        password = request.form.get('password')

        admin_username = os.environ.get('POWERTRACK_ADMIN_USERNAME')
        admin_password = os.environ.get('POWERTRACK_ADMIN_PASSWORD')

        if (
            admin_username
            and admin_password
            and username == admin_username
            and password == admin_password
        ):

            session['admin_logged_in'] = True

            return redirect('/admin')

        return render_template(
            'login.html',
            error='Invalid username or password'
        )

    return render_template('login.html')


@app.route('/logout')
def logout():

    session.pop('admin_logged_in', None)

    return redirect('/login')


if __name__ == '__main__':

    create_table()

    app.run(debug=False)