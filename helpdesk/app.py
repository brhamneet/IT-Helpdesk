
import hmac
import os
import re
import secrets
import sqlite3
from functools import wraps
from pathlib import Path

import click
from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash


# --------------------------------------------------
# APPLICATION CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent

app = Flask(__name__)

app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
    DATABASE=os.environ.get(
        "DATABASE_PATH",
        str(BASE_DIR / "helpdesk.db")
    ),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    MAX_CONTENT_LENGTH=2 * 1024 * 1024,
)


# --------------------------------------------------
# DATABASE INITIALIZATION
# --------------------------------------------------

def initialize_database():
    """Create database tables automatically if they do not exist."""

    database_path = Path(app.config["DATABASE"])
    database_path.parent.mkdir(parents=True, exist_ok=True)

    schema_path = BASE_DIR / "schema.sql"

    if not schema_path.exists():
        raise FileNotFoundError(
            f"Database schema file not found: {schema_path}"
        )

    with sqlite3.connect(database_path) as connection:
        with open(schema_path, "r", encoding="utf-8") as schema:
            connection.executescript(schema.read())

    print("Database initialized successfully.")


# Initialize database when the application starts.
initialize_database()


# --------------------------------------------------
# CONSTANTS
# --------------------------------------------------

CATEGORIES = [
    "Hardware",
    "Software",
    "Network",
    "Account access",
    "Other",
]

PRIORITIES = [
    "Low",
    "Medium",
    "High",
    "Critical",
]

STATUSES = [
    "Open",
    "In progress",
    "Resolved",
    "Closed",
]

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# --------------------------------------------------
# DATABASE CONNECTION
# --------------------------------------------------

def db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA busy_timeout = 5000")

    return g.db


@app.teardown_appcontext
def close_db(_error):
    connection = g.pop("db", None)

    if connection is not None:
        connection.close()


def run(sql, args=()):
    connection = db()
    cursor = connection.execute(sql, args)
    connection.commit()

    return cursor


def add_user(name, email, password, role):
    run(
        """
        INSERT INTO users(name, email, password, role)
        VALUES (?, ?, ?, ?)
        """,
        (
            name,
            email.lower(),
            generate_password_hash(password),
            role,
        ),
    )


# --------------------------------------------------
# FLASK CLI COMMANDS
# --------------------------------------------------

@app.cli.command("init-db")
def init_db():
    """Initialize the database."""

    initialize_database()
    click.echo("Database ready.")


@app.cli.command("create-staff")
@click.argument("name")
@click.argument("email")
@click.password_option()
def create_staff(name, email, password):
    """Create an IT agent account."""

    name = name.strip()
    email = email.strip().lower()

    if (
        not name
        or not EMAIL_RE.match(email)
        or len(password) < 10
    ):
        raise click.ClickException(
            "Provide a name, valid email, and password "
            "of at least 10 characters."
        )

    try:
        add_user(name, email, password, "agent")

    except sqlite3.IntegrityError:
        raise click.ClickException(
            "That email address is already registered."
        )

    click.echo("IT agent created.")


# --------------------------------------------------
# USER AUTHENTICATION AND SECURITY
# --------------------------------------------------

@app.before_request
def load_user_and_check_csrf():

    g.user = None

    if session.get("uid") is not None:

        g.user = db().execute(
            """
            SELECT id, name, email, role
            FROM users
            WHERE id = ?
            """,
            (session["uid"],),
        ).fetchone()

        if g.user is None:
            session.clear()

    if request.method == "POST":

        expected = session.get("csrf")
        supplied = request.form.get("csrf", "")

        if (
            not expected
            or not hmac.compare_digest(expected, supplied)
        ):
            abort(
                400,
                description=(
                    "Invalid or missing security token. "
                    "Please reload the page."
                ),
            )


@app.context_processor
def inject_template_values():

    session.setdefault("csrf", secrets.token_urlsafe(32))

    return {
        "csrf": session["csrf"],
        "CATEGORIES": CATEGORIES,
        "PRIORITIES": PRIORITIES,
        "STATUSES": STATUSES,
    }


def login_required(view):

    @wraps(view)
    def wrapped(*args, **kwargs):

        if g.user is None:
            return redirect(
                url_for("login", next=request.path)
            )

        return view(*args, **kwargs)

    return wrapped


def agent_required(view):

    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):

        if g.user["role"] != "agent":
            abort(403)

        return view(*args, **kwargs)

    return wrapped


# --------------------------------------------------
# EMPLOYEE REGISTRATION
# --------------------------------------------------

@app.route("/register", methods=["GET", "POST"])
def register():

    if g.user:
        return redirect(url_for("index"))

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if (
            not name
            or len(name) > 80
            or not EMAIL_RE.match(email)
            or len(email) > 254
        ):
            flash(
                "Enter a name (up to 80 characters) "
                "and a valid email address."
            )

        elif len(password) < 10:

            flash(
                "Password must contain at least 10 characters."
            )

        else:

            try:
                add_user(
                    name,
                    email,
                    password,
                    "employee",
                )

                flash(
                    "Account created. You can now log in."
                )

                return redirect(url_for("login"))

            except sqlite3.IntegrityError:

                flash(
                    "That email address is already registered."
                )

    return render_template("auth.html", register=True)


# --------------------------------------------------
# LOGIN
# --------------------------------------------------

@app.route("/login", methods=["GET", "POST"])
def login():

    if g.user:
        return redirect(url_for("index"))

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = db().execute(
            "SELECT * FROM users WHERE email = ?",
            (email,),
        ).fetchone()

        if user and check_password_hash(
            user["password"],
            password,
        ):

            session.clear()

            session["uid"] = user["id"]
            session["csrf"] = secrets.token_urlsafe(32)

            destination = request.args.get("next", "")

            # Prevent external redirects.
            if (
                destination.startswith("/")
                and not destination.startswith("//")
            ):
                return redirect(destination)

            return redirect(url_for("index"))

        flash("Email or password is incorrect.")

    return render_template("auth.html", register=False)


# --------------------------------------------------
# LOGOUT
# --------------------------------------------------

@app.post("/logout")
@login_required
def logout():

    session.clear()

    flash("You have been logged out.")

    return redirect(url_for("login"))


# --------------------------------------------------
# DASHBOARD
# --------------------------------------------------

@app.route("/")
@login_required
def index():

    where = []
    args = []

    if g.user["role"] != "agent":

        where.append("t.user_id = ?")
        args.append(g.user["id"])

    status = request.args.get("status", "")
    priority = request.args.get("priority", "")
    query = request.args.get("q", "").strip()[:120]

    if status in STATUSES:

        where.append("t.status = ?")
        args.append(status)

    if priority in PRIORITIES:

        where.append("t.priority = ?")
        args.append(priority)

    if query:

        where.append("t.title LIKE ?")
        args.append(f"%{query}%")

    scope = " AND ".join(where) if where else "1 = 1"

    count_where = []
    count_args = []

    if g.user["role"] != "agent":

        count_where.append("user_id = ?")
        count_args.append(g.user["id"])

    count_scope = (
        " AND ".join(count_where)
        if count_where
        else "1 = 1"
    )

    counts = dict(
        db().execute(
            f"""
            SELECT status, COUNT(*)
            FROM tickets
            WHERE {count_scope}
            GROUP BY status
            """,
            count_args,
        ).fetchall()
    )

    tickets = db().execute(
        f"""
        SELECT
            t.*,
            u.name AS requester,
            a.name AS agent
        FROM tickets AS t
        JOIN users AS u ON u.id = t.user_id
        LEFT JOIN users AS a ON a.id = t.agent_id
        WHERE {scope}
        ORDER BY t.id DESC
        LIMIT 200
        """,
        args,
    ).fetchall()

    return render_template(
        "index.html",
        tickets=tickets,
        counts=counts,
        search_query=query,
    )


# --------------------------------------------------
# CREATE SUPPORT TICKET
# --------------------------------------------------

@app.route("/tickets/new", methods=["GET", "POST"])
@login_required
def new_ticket():

    if request.method == "POST":

        form = request.form

        title = form.get("title", "").strip()
        description = form.get("description", "").strip()
        category = form.get("category", "")
        priority = form.get("priority", "")

        if (
            not title
            or len(title) > 120
            or not description
            or len(description) > 10000
        ):

            flash(
                "Title is required (up to 120 characters); "
                "description is required (up to 10,000 characters)."
            )

        elif (
            category not in CATEGORIES
            or priority not in PRIORITIES
        ):

            flash(
                "Select a valid category and priority."
            )

        else:

            cursor = run(
                """
                INSERT INTO tickets(
                    user_id,
                    title,
                    description,
                    category,
                    priority
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    g.user["id"],
                    title,
                    description,
                    category,
                    priority,
                ),
            )

            return redirect(
                url_for("ticket", tid=cursor.lastrowid)
            )

    return render_template("new.html")


# --------------------------------------------------
# TICKET DETAILS AND MANAGEMENT
# --------------------------------------------------

@app.route("/tickets/<int:tid>", methods=["GET", "POST"])
@login_required
def ticket(tid):

    ticket_row = db().execute(
        """
        SELECT
            t.*,
            u.name AS requester
        FROM tickets AS t
        JOIN users AS u ON u.id = t.user_id
        WHERE t.id = ?
        """,
        (tid,),
    ).fetchone()

    is_agent = g.user["role"] == "agent"

    if (
        ticket_row is None
        or (
            not is_agent
            and ticket_row["user_id"] != g.user["id"]
        )
    ):
        abort(404)

    if request.method == "POST":

        form = request.form

        # ADD COMMENT
        if "comment" in form:

            comment = form.get("comment", "").strip()

            if not comment or len(comment) > 5000:

                flash(
                    "Comment is required and must be "
                    "5,000 characters or fewer."
                )

            else:

                run(
                    """
                    INSERT INTO comments(
                        ticket_id,
                        user_id,
                        body
                    )
                    VALUES (?, ?, ?)
                    """,
                    (
                        tid,
                        g.user["id"],
                        comment,
                    ),
                )

                flash("Comment added.")

        # AGENT TICKET MANAGEMENT
        elif is_agent:

            status = form.get("status", "")
            priority = form.get("priority", "")
            agent_value = form.get("agent_id", "")

            if (
                status not in STATUSES
                or priority not in PRIORITIES
            ):

                flash(
                    "Select a valid status and priority."
                )

            else:

                if agent_value == "":

                    agent_id = None

                else:

                    try:
                        agent_id = int(agent_value)

                    except ValueError:
                        abort(400)

                    valid_agent = db().execute(
                        """
                        SELECT id
                        FROM users
                        WHERE id = ? AND role = 'agent'
                        """,
                        (agent_id,),
                    ).fetchone()

                    if valid_agent is None:
                        abort(400)

                run(
                    """
                    UPDATE tickets
                    SET
                        status = ?,
                        priority = ?,
                        agent_id = ?
                    WHERE id = ?
                    """,
                    (
                        status,
                        priority,
                        agent_id,
                        tid,
                    ),
                )

                flash("Ticket updated.")

        else:

            abort(403)

        return redirect(
            url_for("ticket", tid=tid)
        )

    # LOAD COMMENTS
    comments = db().execute(
        """
        SELECT
            c.*,
            u.name
        FROM comments AS c
        JOIN users AS u ON u.id = c.user_id
        WHERE c.ticket_id = ?
        ORDER BY c.id
        """,
        (tid,),
    ).fetchall()

    # LOAD AGENTS
    agents = db().execute(
        """
        SELECT id, name
        FROM users
        WHERE role = 'agent'
        ORDER BY name
        """
    ).fetchall() if is_agent else []

    return render_template(
        "ticket.html",
        t=ticket_row,
        comments=comments,
        is_agent=is_agent,
        agents=agents,
    )


# --------------------------------------------------
# ERROR HANDLING
# --------------------------------------------------

@app.errorhandler(413)
def request_too_large(_error):

    return (
        "Request too large. Maximum request size is 2 MB.",
        413,
    )
