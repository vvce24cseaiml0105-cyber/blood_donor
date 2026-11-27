"""
Online Blood Donor Finder - Flask application entry point.

Run locally:   python app.py          (or)   flask --app app run --debug
Initialise DB: flask --app app init-db --seed
Production:    gunicorn -w 3 -b 0.0.0.0:8000 "app:create_app()"
"""
import logging
import os
import secrets
from datetime import date

import click
import pymysql
from flask import Flask, g, render_template, request
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix

import database as db
from auth_utils import load_current_user
from config import config_by_name
import karnataka
import stock
from validators import AVAILABILITY, BLOOD_GROUPS, GENDERS, URGENCY_LEVELS

csrf = CSRFProtect()

CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; "
    "img-src 'self' data: https://tile.openstreetmap.org; "  # map tiles on /mysuru
    "connect-src 'self'; "
    "frame-ancestors 'none'; form-action 'self'; base-uri 'self'"
)


def create_app(config_name=None):
    config_name = config_name or os.environ.get("APP_ENV", "development")
    app = Flask(__name__)
    app.config.from_object(config_by_name[config_name])

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if not app.config.get("SECRET_KEY"):
        if config_name == "production":
            raise RuntimeError("SECRET_KEY must be set in production (see .env.example).")
        app.config["SECRET_KEY"] = secrets.token_hex(32)
        app.logger.warning("SECRET_KEY not set - using a temporary key (sessions reset on restart).")

    if app.config.get("BEHIND_PROXY"):
        # Trust X-Forwarded-* headers from Nginx / the AWS Application Load Balancer
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    csrf.init_app(app)
    db.init_app(app)

    from routes.admin import admin_bp
    from routes.auth import auth_bp
    from routes.donor import donor_bp
    from routes.camps import camps_bp
    from routes.emergency import emergency_bp
    from routes.finder import finder_bp
    from routes.forecast import forecast_bp
    from routes.hospital import hospital_bp
    from routes.live import live_bp
    from routes.main import main_bp

    for bp in (main_bp, auth_bp, donor_bp, admin_bp, emergency_bp, forecast_bp, live_bp, finder_bp, hospital_bp, camps_bp):
        app.register_blueprint(bp)

    _register_hooks(app)
    _register_error_handlers(app)
    _register_cli(app)
    return app


def _register_hooks(app):
    @app.before_request
    def _load_user():
        g.user = None
        if request.endpoint in (None, "static", "main.health"):
            return
        load_current_user()

    @app.after_request
    def _security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(self), camera=(), microphone=()")
        response.headers.setdefault("Content-Security-Policy", CSP)
        if request.endpoint != "static" and g.get("user") is not None:
            response.headers["Cache-Control"] = "no-store"
        return response

    def _demo_flag():
        try:
            return stock.has_demo_data()
        except Exception:  # noqa: BLE001 - never break a page (e.g. error pages while the DB is down)
            return False

    @app.context_processor
    def _inject_globals():
        return {
            "current_user": g.get("user"),
            "BLOOD_GROUPS": BLOOD_GROUPS,
            "GENDERS": GENDERS,
            "AVAILABILITY": AVAILABILITY,
            "URGENCY_LEVELS": URGENCY_LEVELS,
            "current_year": date.today().year,
            "today_iso": date.today().isoformat(),
            "KA_CITIES": karnataka.MYSURU_TOWNS,
            "DEMO_DATA": _demo_flag(),
            "BLOOD_COMPONENTS": stock.COMPONENTS,
            "KA_HOSPITALS": karnataka.hospital_names(),
        }


def _register_error_handlers(app):
    def _render(code, title, message):
        return render_template("error.html", code=code, title=title, message=message), code

    @app.errorhandler(400)
    def _bad_request(_e):
        return _render(400, "Bad request", "The request could not be processed.")

    @app.errorhandler(CSRFError)
    def _csrf_error(_e):
        return _render(400, "Session expired", "Your form session expired or was invalid. Please go back, refresh the page and try again.")

    @app.errorhandler(403)
    def _forbidden(_e):
        return _render(403, "Access denied", "You do not have permission to view this page.")

    @app.errorhandler(404)
    def _not_found(_e):
        return _render(404, "Page not found", "The page you are looking for does not exist or was moved.")

    # MySQL client/server error codes meaning "cannot connect / wrong credentials / no database"
    connection_errors = {1045, 1049, 1146, 2002, 2003, 2005, 2006, 2013}

    @app.errorhandler(pymysql.err.MySQLError)
    def _db_error(e):
        g.user = None
        code = e.args[0] if e.args else None
        if code in connection_errors:
            app.logger.error("Database unavailable: %s", e)
            return _render(503, "Database unavailable", "We could not reach the MySQL database. Check that MySQL is running and the DB_* settings in your .env file are correct, then run 'flask --app app init-db'.")
        app.logger.exception("Database error")
        return _render(500, "Something went wrong", "The database rejected this operation. Please check your input and try again.")

    @app.errorhandler(500)
    def _server_error(_e):
        return _render(500, "Something went wrong", "An unexpected error occurred. Please try again shortly.")


def _register_cli(app):
    @app.cli.command("init-db")
    @click.option("--seed", is_flag=True, help="Also load clearly-labelled sample test data.")
    @click.option("--drop", is_flag=True, help="DROP and recreate the database first (deletes all data).")
    def init_db_command(seed, drop):
        """Create the blood_donor_finder database, tables and first admin."""
        if drop:
            click.confirm(f"This will permanently delete database '{app.config['DB_NAME']}'. Continue?", abort=True)
        created = db.init_db(app.config, seed=seed, drop=drop)
        click.echo(f"Database '{app.config['DB_NAME']}' is ready.")
        if created:
            click.echo(f"Admin account created: {app.config['ADMIN_EMAIL']}")
        elif not app.config.get("ADMIN_PASSWORD"):
            click.echo("No admin created - set ADMIN_EMAIL and ADMIN_PASSWORD in .env and run again.")
        if seed:
            click.echo("Sample TEST donors loaded (password for all: Donor@123).")

    @app.cli.command("create-admin")
    @click.option("--email", required=True)
    @click.option("--name", default="Administrator", show_default=True)
    @click.option("--password", default=None, help="Leave out to generate a strong one.")
    @click.option("--owner", is_flag=True, help="Make this the OWNER account (can manage other admins).")
    def create_admin_command(email, name, password, owner):
        """Create an administrator account (prints the password once)."""
        import secrets as _secrets

        from validators import validate_password

        password = password or ("Admin" + _secrets.token_urlsafe(9).replace("-", "x").replace("_", "y") + "7")
        problems = validate_password(password)
        if problems:
            raise click.ClickException(" ".join(problems.values()))
        if db.query("SELECT 1 FROM users WHERE email = %s", (email.strip().lower(),), one=True):
            raise click.ClickException("An account with this email already exists.")
        with db.transaction() as cur:
            db.create_admin(cur, email, password, name, is_owner=owner)
        click.echo(f"{'Owner' if owner else 'Admin'} created: {email.strip().lower()} / {password}")

    @app.cli.command("seed-demo")
    def seed_demo_command():
        """Load clearly flagged demo stock and blood-bank logins for Mysuru hospitals."""
        import demo

        result = demo.seed()
        click.echo(f"Demo stock loaded: {result['units']} units. Demo blood-bank logins:")
        for hospital, email, password in result["logins"]:
            click.echo(f"  {hospital}: {email} / {password}")
        click.echo("Remove it all with: flask --app app clear-demo")

    @app.cli.command("clear-demo")
    def clear_demo_command():
        """Remove all demo stock, demo check-ins and demo blood-bank logins."""
        import demo

        click.echo(f"Removed {demo.clear()} demo units and the demo blood-bank logins.")

    @app.cli.command("export-xlsx")
    @click.option("--out", default=None, help="Output path (default: database/export/<timestamped name>.xlsx).")
    def export_xlsx_command(out):
        """Export donors, requests, donations, units, stock, logins and the activity log to Excel."""
        import export_xlsx as xl

        path = out or os.path.join(os.path.dirname(os.path.abspath(__file__)), "database", "export", xl.filename())
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(xl.build_workbook().getvalue())
        click.echo(f"Excel log written to {path}")

    @app.cli.command("fl-train")
    @click.option("--rounds", default=30, show_default=True, help="Federated rounds (server <-> hospitals).")
    @click.option("--local-epochs", default=5, show_default=True, help="Training passes inside each hospital per round.")
    @click.option("--dp-noise", default=0.0, show_default=True,
                  help="Differential-privacy noise multiplier added to each hospital's update (0 = off).")
    @click.option("--secure-agg/--no-secure-agg", default=True, show_default=True,
                  help="Secure aggregation: the server sees only the sum of the hospitals' masked updates.")
    def fl_train_command(rounds, local_epochs, dp_noise, secure_agg):
        """Train the blood-demand model with federated learning (FedAvg) across hospitals."""
        from federated.server import MODEL_PATH, run_federated_training

        click.echo("Federated training across hospitals - raw data stays inside each hospital.")
        click.echo(f"Secure aggregation: {'ON (server sees only the sum of masked updates)' if secure_agg else 'off'}\n")
        result = run_federated_training(rounds=rounds, local_epochs=local_epochs, dp_noise=dp_noise,
                                        secure_aggregation=secure_agg, log=click.echo)
        click.echo("\nEach hospital's validation error (units/week):")
        for b in result["baselines"]["local_only"]:
            click.echo(f"  {b['hospital']}: trained alone {b['mae_alone']:.2f}  ->  federated {b['mae_federated']:.2f}")
        click.echo(f"Centralised reference (all data pooled - what FL avoids): {result['baselines']['centralised_mae']:.2f}")
        click.echo(f"\nGlobal model saved to {MODEL_PATH}")
        click.echo("Open /forecast in the app to see the shortage forecast.")


app = create_app()

if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", 5000)))
