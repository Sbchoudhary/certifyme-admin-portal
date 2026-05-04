import json
import logging
import os
import secrets
from datetime import datetime, timedelta

from flask import Flask, jsonify, request, send_from_directory, session

from config import DevelopmentConfig, ProductionConfig, TestingConfig
from models import Admin, Opportunity, PasswordResetToken, db

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s %(levelname)s %(name)s: %(message)s',
)
logger = logging.getLogger(__name__)


def _enable_sqlite_wal(app: Flask) -> None:
    """Enable WAL journal mode for file-based SQLite databases.

    WAL allows one writer and multiple concurrent readers, which dramatically
    improves throughput under the threaded Gunicorn worker model.
    """
    import sqlite3

    from sqlalchemy import event as sa_event
    from sqlalchemy.engine import Engine

    @sa_event.listens_for(Engine, 'connect')
    def _set_pragmas(dbapi_conn, _record):
        if not isinstance(dbapi_conn, sqlite3.Connection):
            return
        cur = dbapi_conn.cursor()
        cur.execute('PRAGMA journal_mode=WAL')
        cur.execute('PRAGMA synchronous=NORMAL')
        cur.execute('PRAGMA cache_size=10000')
        cur.execute('PRAGMA temp_store=MEMORY')
        cur.close()


def create_app(config=None):
    app = Flask(__name__, static_folder='sky', static_url_path='/static')

    # --- configuration ---
    if config is not None:
        app.config.from_object(config)
    else:
        env = os.environ.get('FLASK_ENV', 'development')
        app.config.from_object(
            ProductionConfig if env == 'production' else DevelopmentConfig
        )

    db.init_app(app)

    db_uri: str = app.config['SQLALCHEMY_DATABASE_URI']
    if 'sqlite' in db_uri and ':memory:' not in db_uri and not app.testing:
        _enable_sqlite_wal(app)

    with app.app_context():
        db.create_all()

    _register_routes(app)
    return app


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_admin_id() -> int | None:
    return session.get('admin_id')


def _parse_skills(raw) -> str:
    """Return a JSON string list from either a list or comma-separated string."""
    if isinstance(raw, list):
        return json.dumps([s.strip() for s in raw if str(s).strip()])
    return json.dumps([s.strip() for s in str(raw).split(',') if s.strip()])


def _parse_max_applicants(value) -> int | None:
    if value is None or value == '':
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Route registration
# ---------------------------------------------------------------------------

def _register_routes(app: Flask) -> None:

    # ------------------------------------------------------------------ #
    # Static / HTML serving                                               #
    # ------------------------------------------------------------------ #

    @app.route('/')
    def index():
        return send_from_directory('sky', 'admin.html')

    @app.route('/<path:filename>')
    def static_files(filename):
        return send_from_directory('sky', filename)

    # ------------------------------------------------------------------ #
    # Auth                                                                #
    # ------------------------------------------------------------------ #

    @app.route('/api/auth/signup', methods=['POST'])
    def signup():
        data = request.get_json(silent=True) or {}
        full_name = (data.get('fullName') or '').strip()
        email = (data.get('email') or '').strip().lower()
        password = data.get('password') or ''

        if not full_name:
            return jsonify({'success': False, 'message': 'Full name is required'}), 400
        if not email:
            return jsonify({'success': False, 'message': 'Email is required'}), 400
        if len(password) < 8:
            return jsonify({'success': False, 'message': 'Password must be at least 8 characters'}), 400

        if Admin.query.filter_by(email=email).first():
            return jsonify({'success': False, 'message': 'An account with this email already exists'}), 409

        admin = Admin(full_name=full_name, email=email)
        admin.set_password(password)
        db.session.add(admin)
        db.session.commit()

        logger.info('New admin registered: %s', email)
        return jsonify({'success': True, 'message': 'Account created successfully'}), 201

    @app.route('/api/auth/login', methods=['POST'])
    def login():
        data = request.get_json(silent=True) or {}
        email = (data.get('email') or '').strip().lower()
        password = data.get('password') or ''
        remember_me = bool(data.get('rememberMe', False))

        admin = Admin.query.filter_by(email=email).first()
        if not admin or not admin.check_password(password):
            return jsonify({'success': False, 'message': 'Invalid email or password'}), 401

        session['admin_id'] = admin.id
        session['admin_email'] = admin.email
        session['admin_name'] = admin.full_name
        session.permanent = remember_me

        logger.info('Admin logged in: %s', email)
        return jsonify({
            'success': True,
            'message': 'Login successful',
            'admin': {'email': admin.email, 'name': admin.full_name},
        })

    @app.route('/api/auth/logout', methods=['POST'])
    def logout():
        session.clear()
        return jsonify({'success': True, 'message': 'Logged out successfully'})

    @app.route('/api/auth/check', methods=['GET'])
    def check_auth():
        if 'admin_id' in session:
            return jsonify({
                'authenticated': True,
                'admin': {
                    'email': session.get('admin_email'),
                    'name': session.get('admin_name'),
                },
            })
        return jsonify({'authenticated': False}), 401

    @app.route('/api/auth/forgot-password', methods=['POST'])
    def forgot_password():
        data = request.get_json(silent=True) or {}
        email = (data.get('email') or '').strip().lower()

        if not email:
            return jsonify({'success': False, 'message': 'Email is required'}), 400

        admin = Admin.query.filter_by(email=email).first()
        if admin:
            # Invalidate any outstanding unused tokens for this admin
            (PasswordResetToken.query
             .filter_by(admin_id=admin.id, used=False)
             .update({'used': True}))

            token = secrets.token_urlsafe(48)
            reset_token = PasswordResetToken(
                admin_id=admin.id,
                token=token,
                expires_at=datetime.utcnow() + timedelta(hours=1),
            )
            db.session.add(reset_token)
            db.session.commit()

            # No email sending — log the link internally as required
            reset_link = f'http://localhost:5000/reset-password/{token}'
            logger.info('Password reset link for %s: %s', email, reset_link)

        # Always return the same response (privacy: don't reveal whether email exists)
        return jsonify({
            'success': True,
            'message': 'If this email is registered, a reset link has been generated.',
        })

    @app.route('/api/auth/reset-password/<token>', methods=['POST'])
    def reset_password(token):
        data = request.get_json(silent=True) or {}
        new_password = data.get('password') or ''

        if len(new_password) < 8:
            return jsonify({'success': False, 'message': 'Password must be at least 8 characters'}), 400

        reset_token = PasswordResetToken.query.filter_by(token=token, used=False).first()
        if not reset_token:
            return jsonify({'success': False, 'message': 'Invalid or expired reset link'}), 400

        if datetime.utcnow() > reset_token.expires_at:
            reset_token.used = True
            db.session.commit()
            return jsonify({
                'success': False,
                'message': 'This reset link has expired. Please request a new one.',
            }), 400

        admin = db.session.get(Admin, reset_token.admin_id)
        admin.set_password(new_password)
        reset_token.used = True
        db.session.commit()

        logger.info('Password reset completed for admin_id=%s', admin.id)
        return jsonify({'success': True, 'message': 'Password reset successfully'})

    # ------------------------------------------------------------------ #
    # Opportunities                                                       #
    # ------------------------------------------------------------------ #

    @app.route('/api/opportunities', methods=['GET'])
    def get_opportunities():
        admin_id = _get_admin_id()
        if not admin_id:
            return jsonify({'success': False, 'message': 'Authentication required'}), 401

        opps = (Opportunity.query
                .filter_by(admin_id=admin_id)
                .order_by(Opportunity.created_at.desc())
                .all())
        return jsonify({'success': True, 'opportunities': [o.to_dict() for o in opps]})

    @app.route('/api/opportunities', methods=['POST'])
    def create_opportunity():
        admin_id = _get_admin_id()
        if not admin_id:
            return jsonify({'success': False, 'message': 'Authentication required'}), 401

        data = request.get_json(silent=True) or {}

        required = ['name', 'duration', 'startDate', 'description', 'skills', 'category', 'futureOpportunities']
        for field in required:
            if not data.get(field):
                return jsonify({'success': False, 'message': f'Field "{field}" is required'}), 400

        opp = Opportunity(
            admin_id=admin_id,
            name=data['name'].strip(),
            duration=data['duration'].strip(),
            start_date=data['startDate'].strip(),
            description=data['description'].strip(),
            skills=_parse_skills(data['skills']),
            category=data['category'].strip(),
            future_opportunities=data['futureOpportunities'].strip(),
            max_applicants=_parse_max_applicants(data.get('maxApplicants')),
        )
        db.session.add(opp)
        db.session.commit()

        logger.info('Opportunity created: %r by admin_id=%s', opp.name, admin_id)
        return jsonify({'success': True, 'opportunity': opp.to_dict()}), 201

    @app.route('/api/opportunities/<int:opp_id>', methods=['GET'])
    def get_opportunity(opp_id):
        admin_id = _get_admin_id()
        if not admin_id:
            return jsonify({'success': False, 'message': 'Authentication required'}), 401

        opp = Opportunity.query.filter_by(id=opp_id, admin_id=admin_id).first()
        if not opp:
            return jsonify({'success': False, 'message': 'Opportunity not found'}), 404
        return jsonify({'success': True, 'opportunity': opp.to_dict()})

    @app.route('/api/opportunities/<int:opp_id>', methods=['PUT'])
    def update_opportunity(opp_id):
        admin_id = _get_admin_id()
        if not admin_id:
            return jsonify({'success': False, 'message': 'Authentication required'}), 401

        opp = Opportunity.query.filter_by(id=opp_id, admin_id=admin_id).first()
        if not opp:
            return jsonify({'success': False, 'message': 'Opportunity not found'}), 404

        data = request.get_json(silent=True) or {}

        required = ['name', 'duration', 'startDate', 'description', 'skills', 'category', 'futureOpportunities']
        for field in required:
            if not data.get(field):
                return jsonify({'success': False, 'message': f'Field "{field}" is required'}), 400

        opp.name = data['name'].strip()
        opp.duration = data['duration'].strip()
        opp.start_date = data['startDate'].strip()
        opp.description = data['description'].strip()
        opp.skills = _parse_skills(data['skills'])
        opp.category = data['category'].strip()
        opp.future_opportunities = data['futureOpportunities'].strip()
        opp.max_applicants = _parse_max_applicants(data.get('maxApplicants'))
        db.session.commit()

        logger.info('Opportunity updated: %r by admin_id=%s', opp.name, admin_id)
        return jsonify({'success': True, 'opportunity': opp.to_dict()})

    @app.route('/api/opportunities/<int:opp_id>', methods=['DELETE'])
    def delete_opportunity(opp_id):
        admin_id = _get_admin_id()
        if not admin_id:
            return jsonify({'success': False, 'message': 'Authentication required'}), 401

        opp = Opportunity.query.filter_by(id=opp_id, admin_id=admin_id).first()
        if not opp:
            return jsonify({'success': False, 'message': 'Opportunity not found'}), 404

        opp_name = opp.name
        db.session.delete(opp)
        db.session.commit()

        logger.info('Opportunity deleted: %r by admin_id=%s', opp_name, admin_id)
        return jsonify({'success': True, 'message': 'Opportunity deleted successfully'})

    # ------------------------------------------------------------------ #
    # Health check (useful for load-balancer probes)                     #
    # ------------------------------------------------------------------ #

    @app.route('/api/health', methods=['GET'])
    def health():
        return jsonify({'status': 'ok', 'timestamp': datetime.utcnow().isoformat()})
