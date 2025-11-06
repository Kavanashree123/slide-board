from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from flask_socketio import SocketIO
import psycopg2
from datetime import datetime

# ---------------- APP CONFIG -----------------
app = Flask(__name__)
app.secret_key = 'your_secret_key_here'  # change for production
socketio = SocketIO(app, cors_allowed_origins="*")

# ---------------- DB CONFIG -----------------
db_config = {
    'host': 'localhost',
    'database': 'demo2',
    'user': 'postgres',
    'password': 'kavana123'
}

def get_db_connection():
    return psycopg2.connect(**db_config)

# ---------------- TABLE CREATION / MIGRATIONS -----------------
def create_tables_and_migrate():
    """
    Ensure tables exist and add missing columns if necessary.
    This is safe to run at startup (idempotent).
    """
    conn = get_db_connection()
    cur = conn.cursor()

    # Create users table
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id SERIAL PRIMARY KEY,
            name VARCHAR(100) NOT NULL,
            email VARCHAR(100) UNIQUE NOT NULL,
            password VARCHAR(255) NOT NULL
        );
    """)

    # Create tasks table if it doesn't exist
    cur.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id SERIAL PRIMARY KEY,
            title VARCHAR(255) NOT NULL,
            assigned_to VARCHAR(255),
            task_type VARCHAR(50),
            duration VARCHAR(50),
            status VARCHAR(20) DEFAULT 'todo'
            -- project_name added below via ALTER if missing
        );
    """)

    # Ensure tasks.project_name column exists (migrate older DBs)
    cur.execute("""
        ALTER TABLE tasks
        ADD COLUMN IF NOT EXISTS project_name VARCHAR(255);
    """)

    # Create task_history table if it doesn't exist
    cur.execute("""
        CREATE TABLE IF NOT EXISTS task_history (
            id SERIAL PRIMARY KEY,
            project_name VARCHAR(255),
            title VARCHAR(255),
            assigned_to VARCHAR(255),
            duration VARCHAR(100),
            status VARCHAR(50),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)

    # Ensure created_at exists in task_history (defensive)
    cur.execute("""
        ALTER TABLE task_history
        ADD COLUMN IF NOT EXISTS created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP;
    """)

    conn.commit()
    cur.close()
    conn.close()
    print("✅ Tables ensured and migrations applied (users, tasks, task_history).")

# Run migrations at startup
create_tables_and_migrate()

# ---------------- AUTH ROUTES -----------------
@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('home_page'))
    return redirect(url_for('login'))

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = request.form.get('name')
        email = request.form.get('email')
        password = request.form.get('password')
        hashed_pw = generate_password_hash(password)

        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("INSERT INTO users (name, email, password) VALUES (%s, %s, %s)",
                        (name, email, hashed_pw))
            conn.commit()
            flash("✅ Registration successful! Please log in.", "success")
            return redirect(url_for('login'))
        except psycopg2.IntegrityError:
            conn.rollback()
            flash("⚠️ Email already exists.", "danger")
        finally:
            cur.close()
            conn.close()
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')

        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT id, name, email, password FROM users WHERE email = %s", (email,))
        user = cur.fetchone()
        cur.close()
        conn.close()

        if user and check_password_hash(user[3], password):
            session['user_id'] = user[0]
            session['user_name'] = user[1]
            flash("🎉 Login successful!", "success")
            return redirect(url_for('home_page'))
        else:
            flash("❌ Invalid email or password.", "danger")
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash("👋 You have been logged out.", "info")
    return redirect(url_for('login'))

# ---------------- MAIN PAGES -----------------
@app.route('/home')
def home_page():
    if 'user_id' not in session:
        flash("Please log in first.", "warning")
        return redirect(url_for('login'))
    return render_template('home.html', name=session.get('user_name', 'User'))

@app.route('/profile')
def profile():
    if 'user_id' not in session:
        flash("Please log in first.", "warning")
        return redirect(url_for('login'))
    user = {
        'name': 'Ram',
        'bio': 'MCA Student',
        'email': 'ram@example.com',
        'phone': '+91 9876543210',
        'branch': 'Computer Applications',
        'project_name': 'NotifyNet Dashboard System',
        'project_status': 'In Progress',
        'project_goal': 'Create a smart college communication platform',
        'next_project': 'AI-powered Attendance Tracker'
    }
    return render_template('profile.html', user=user)

@app.route('/update_profile')
def update_profile():
    return "<h3>Update Profile Page (Coming Soon)</h3>"


# ---------------- PROJECT HEAD -----------------
@app.route('/project_head', methods=['GET', 'POST'])
def project_head():
    if 'user_id' not in session:
        flash("Please log in first.", "warning")
        return redirect(url_for('login'))

    # Password gate for project head
    if 'project_head_authenticated' not in session or not session['project_head_authenticated']:
        if request.method == 'POST':
            password = request.form.get('password')
            if password == '123':
                session['project_head_authenticated'] = True
                flash("✅ Access granted! Welcome Project Head.", "success")
                return redirect(url_for('project_head'))
            else:
                flash("❌ Incorrect password", "danger")
        return render_template('password.html')

    conn = get_db_connection()
    cur = conn.cursor()

    # Add or Update Task
    if request.method == 'POST' and 'title' in request.form:
        task_id = request.form.get('task_id')
        title = request.form.get('title')
        assigned_to = request.form.get('assigned_to')
        task_type = request.form.get('task_type')
        duration = request.form.get('duration')
        status = request.form.get('status', 'todo')
        project_name = session.get('current_project', 'NotifyNet Dashboard')

        if task_id:
            # -------- Update Existing Task --------
            cur.execute("""
                UPDATE tasks
                SET title=%s, assigned_to=%s, task_type=%s, duration=%s, status=%s
                WHERE id=%s
            """, (title, assigned_to, task_type, duration, status, task_id))
            
            # Log update in history with timestamp
            cur.execute("""
                INSERT INTO task_history (project_name, title, assigned_to, duration, status, created_at)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (project_name, title, assigned_to, duration, status, datetime.now()))

            flash("✏️ Task updated successfully!", "success")
        else:
            # -------- Insert New Task --------
            cur.execute("""
                INSERT INTO tasks (title, assigned_to, task_type, duration, status, project_name, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (title, assigned_to, task_type, duration, status, project_name, datetime.now()))

            # Log creation in history
            cur.execute("""
                INSERT INTO task_history (project_name, title, assigned_to, duration, status, created_at)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (project_name, title, assigned_to, duration, status, datetime.now()))

            flash("✅ Task created successfully with timestamp!", "success")

        conn.commit()

    # -------- Fetch All Tasks --------
    cur.execute("SELECT * FROM tasks ORDER BY id DESC")
    tasks = cur.fetchall()

    cur.close()
    conn.close()

    return render_template('project_head.html', tasks=tasks)

# ---------------- DELETE TASK -----------------
@app.route('/delete_task/<int:task_id>')
def delete_task(task_id):
    if 'user_id' not in session:
        flash("Please log in first.", "warning")
        return redirect(url_for('login'))

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM tasks WHERE id=%s", (task_id,))
    conn.commit()
    cur.close()
    conn.close()
    flash("🗑 Task deleted successfully!", "success")
    return redirect(url_for('project_head'))

# ---------------- MODULE PAGES -----------------
@app.route('/frontend')
def frontend():
    if 'user_id' not in session:
        flash("Please log in first.", "warning")
        return redirect(url_for('login'))
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, title, assigned_to, duration FROM tasks WHERE task_type='frontend' ORDER BY id DESC")
    tasks = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('frontend.html', tasks=tasks)

@app.route('/backend')
def backend():
    if 'user_id' not in session:
        flash("Please log in first.", "warning")
        return redirect(url_for('login'))
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, title, assigned_to, duration FROM tasks WHERE task_type='backend' ORDER BY id DESC")
    tasks = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('backend.html', tasks=tasks)

@app.route('/database')
def database():
    if 'user_id' not in session:
        flash("Please log in first.", "warning")
        return redirect(url_for('login'))
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, title, assigned_to, duration FROM tasks WHERE task_type='database' ORDER BY id DESC")
    tasks = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('database.html', tasks=tasks)

# ---------------- KANBAN BOARD -----------------
@app.route('/kanban_board')
def kanban_board():
    if 'user_id' not in session:
        flash("Please log in first.", "warning")
        return redirect(url_for('login'))
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM tasks ORDER BY id DESC")
    tasks = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('kanban_board.html', tasks=tasks)

@app.route('/update_task_status', methods=['POST'])
def update_task_status():
    data = request.get_json()
    task_id = data.get('id')
    new_status = data.get('status')
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("UPDATE tasks SET status = %s WHERE id = %s", (new_status, task_id))
    conn.commit()
    cur.close()
    conn.close()
    socketio.emit('task_updated', {'id': task_id, 'status': new_status})
    return jsonify({'success': True})

# ---------------- DASHBOARD -----------------
@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        flash("Please log in first.", "warning")
        return redirect(url_for('login'))

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM tasks;")
    total_tasks = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM tasks WHERE status = 'inprogress';")
    in_progress = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM tasks WHERE LOWER(status) = 'completed';")
    completed = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM users;")
    team_members = cur.fetchone()[0]
    cur.close()
    conn.close()

    return render_template('dashboard.html',
                           name=session.get('user_name', 'User'),
                           total_tasks=total_tasks,
                           in_progress=in_progress,
                           completed=completed,
                           team_members=team_members)

# ---------------- TASK TIMELINE -----------------
@app.route('/task_timeline')
def task_timeline():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT title, assigned_to, duration, status, created_at
        FROM task_history
        ORDER BY created_at DESC
    """)
    rows = cur.fetchall()
    events = [
        {
            'title': r[0],
            'assigned_to': r[1],
            'duration': r[2],
            'status': r[3],
            'created_at': r[4].strftime("%Y-%m-%d %H:%M") if r[4] else ''
        }
        for r in rows
    ]
    cur.close()
    conn.close()
    return render_template('task_timeline.html', events=events)

# ---------------- AI INSIGHT -----------------
@app.route('/ai_insight')
def ai_insight():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT title, status, duration FROM tasks")
    tasks = cur.fetchall()
    cur.close()
    conn.close()
    completed = len([t for t in tasks if t[1] and t[1].lower() == 'completed'])
    pending = len([t for t in tasks if not (t[1] and t[1].lower() == 'completed')])
    suggestion = ("🎯 Great job! Most tasks are completed!" if completed > pending
                  else "⚙️ You have more pending tasks. Prioritize your workload!")
    return render_template("ai_insight.html", completed=completed, pending=pending, suggestion=suggestion)

@app.route('/index')
def index_page():
    return render_template('index.html')

# ---------------- RUN -----------------
if __name__ == '__main__':
    socketio.run(app, host='127.0.0.1', port=5000, debug=True)
