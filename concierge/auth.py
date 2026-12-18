"""セントラルログイン（central-login-system の OpenID Connect）でのログイン

central-login-system の docs/CENTRAL_LOGIN.md 7 章のとおり。利用者テーブルはこのアプリに持たず、
セントラルの sub・tenant_id・store_id で利用者・法人・店舗を指す。
"""
import functools
from datetime import datetime, timezone
from urllib.parse import urlencode

from authlib.integrations.flask_client import OAuth
from authlib.jose import JsonWebKey, jwt
from flask import (Blueprint, current_app, jsonify, redirect, render_template, request,
                   session, url_for)

bp = Blueprint('auth', __name__)
oauth = OAuth()

BACKCHANNEL_EVENT = 'http://schemas.openid.net/event/backchannel-logout'
USER_KEYS = ('sub', 'sid', 'name', 'preferred_username', 'email', 'role',
             'tenant_id', 'tenant_name', 'store_id', 'store_name', 'is_owner')


def oidc_configured(app=None):
    cfg = (app or current_app).config
    return bool(cfg['OIDC_ISSUER'] and cfg['OIDC_CLIENT_ID'] and cfg['OIDC_CLIENT_SECRET'])


def init_auth(app):
    oauth.init_app(app)
    if oidc_configured(app):
        oauth.register(
            'central',
            client_id=app.config['OIDC_CLIENT_ID'],
            client_secret=app.config['OIDC_CLIENT_SECRET'],
            server_metadata_url=app.config['OIDC_ISSUER'] + '/.well-known/openid-configuration',
            client_kwargs={'scope': 'openid profile email tenant', 'code_challenge_method': 'S256'},
        )
    app.register_blueprint(bp)

    @app.before_request
    def _check_revoked():
        user = session.get('user')
        if not user:
            return None
        logged_in_at = session.get('logged_in_at')
        at = datetime.fromtimestamp(logged_in_at, timezone.utc) if logged_in_at else None
        if current_app.extensions['concierge_db'].is_revoked(user.get('sid'), user.get('sub'), at):
            session.clear()
        return None


def current_user():
    return session.get('user')


def login_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user():
            if request.path.startswith('/api/'):
                return jsonify(error='ログインしてください'), 401
            return redirect(url_for('auth.login', next=request.full_path))
        return view(*args, **kwargs)
    return wrapped


def _safe_next(value):
    # 自サイト内のパスだけ（//evil.com のような外部への移動を防ぐ）
    if value and value.startswith('/') and not value.startswith('//') and '\\' not in value:
        return value.rstrip('?') or '/'
    return '/'


def _start_session(claims, id_token=None):
    session.clear()
    session.permanent = True
    session['user'] = {k: claims.get(k) for k in USER_KEYS}
    session['logged_in_at'] = datetime.now(timezone.utc).timestamp()
    if id_token:
        session['id_token'] = id_token


@bp.route('/login')
def login():
    nxt = _safe_next(request.args.get('next'))
    if oidc_configured():
        session['next'] = nxt
        return oauth.central.authorize_redirect(url_for('auth.callback', _external=True))
    if current_app.config['DEV_LOGIN']:
        _start_session({'sub': 'dev:1', 'sid': None, 'name': '開発 太郎', 'role': 'tenant_admin',
                        'tenant_id': '1', 'tenant_name': '株式会社サンプル'})
        return redirect(nxt)
    # 200 で返す（デプロイのヘルスチェックを通すため）
    return render_template('setup.html'), 200


@bp.route('/switch-tenant')
def switch_tenant():
    """法人（顧問先）を選び直す。セントラルの選択画面が出る"""
    if not oidc_configured():
        return redirect(url_for('index'))
    session['next'] = '/'
    return oauth.central.authorize_redirect(url_for('auth.callback', _external=True), select_context='1')


@bp.route('/auth/callback')
def callback():
    if not oidc_configured():
        return redirect(url_for('index'))
    nxt = session.get('next') or '/'
    token = oauth.central.authorize_access_token()     # 署名・iss・aud・nonce の確認まで行う
    claims = token.get('userinfo') or {}
    if not claims.get('sub'):
        return 'ログインできませんでした', 400
    _start_session(claims, token.get('id_token'))
    return redirect(_safe_next(nxt))


@bp.route('/logout', methods=['POST'])
def logout():
    id_token = session.get('id_token')
    session.clear()
    if oidc_configured():
        meta = oauth.central.load_server_metadata()
        end = meta.get('end_session_endpoint')
        if end:
            params = {'post_logout_redirect_uri': url_for('index', _external=True)}
            if id_token:
                params['id_token_hint'] = id_token
            return redirect(end + '?' + urlencode(params))
    return redirect(url_for('index'))


@bp.route('/auth/backchannel-logout', methods=['POST'])
def backchannel_logout():
    """セントラルでログアウトしたときに届く logout_token を確かめ、そのログインを無効にする"""
    if not oidc_configured():
        return '', 404
    logout_token = request.form.get('logout_token')
    if not logout_token:
        return 'logout_token がありません', 400
    try:
        keys = JsonWebKey.import_key_set(oauth.central.fetch_jwk_set())
        claims = jwt.decode(logout_token, keys, claims_options={
            'iss': {'essential': True, 'value': current_app.config['OIDC_ISSUER']},
            'aud': {'essential': True, 'value': current_app.config['OIDC_CLIENT_ID']},
            'iat': {'essential': True},
        })
        claims.validate(leeway=60)
    except Exception:   # noqa: BLE001  署名・中身が正しくないものは受け付けない
        return 'logout_token が正しくありません', 400
    events = claims.get('events') or {}
    if BACKCHANNEL_EVENT not in events or 'nonce' in claims:
        return 'logout_token が正しくありません', 400
    sid, sub = claims.get('sid'), claims.get('sub')
    if not sid and not sub:
        return 'logout_token が正しくありません', 400
    db = current_app.extensions['concierge_db']
    if sid:
        db.revoke(sid=sid, sub=sub)
    else:
        db.revoke(sub=sub)
    return '', 200
