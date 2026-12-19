"""アプリ上で変えられる設定（Gemini の API キー・声・キャラクター名など）

サーバーの .env を書き換えなくても、システム管理者・アプリ管理者が「設定」画面で変えられる。
画面で保存した値は DB（concierge_settings）に入り、環境変数より優先する。画面で空にすると環境変数の値に戻る。
API キーは SECRET_KEY から作った鍵で暗号化して保存し、画面には末尾 4 文字しか出さない。
"""
import base64
import hashlib
import secrets

from cryptography.fernet import Fernet, InvalidToken
from flask import (Blueprint, abort, current_app, flash, redirect, render_template, request,
                   session, url_for)

from .auth import current_user, login_required

bp = Blueprint('settings', __name__)

# 設定を変えられる人（セントラルの role）
ADMIN_ROLES = ('system_admin', 'app_manager')

VOICES = ['Puck', 'Charon', 'Kore', 'Fenrir', 'Aoede', 'Leda', 'Orus', 'Zephyr']

# name: (設定の名前 = app.config のキー, 画面の名前, 種類, 説明)
FIELDS = [
    ('GEMINI_API_KEY', 'Gemini の API キー', 'secret',
     'Google AI Studio（aistudio.google.com）で作ったキー。保存すると画面には末尾 4 文字だけ出ます'),
    ('GEMINI_LIVE_MODEL', '会話に使うモデル', 'text', '空なら gemini-3.1-flash-live-preview'),
    ('GEMINI_VOICE', '声', 'voice', ''),
    ('CHARACTER_NAME', 'キャラクターの名前', 'text', ''),
    ('OFFICE_NAME', '事務所の名前', 'text', 'AI が「〇〇の音声アシスタントです」と名乗るときに使います'),
    ('LIVE_SESSION_MINUTES', '1 回の会話の上限（分）', 'int', '1〜15'),
    ('LIVE_SESSIONS_PER_HOUR', '1 人が 1 時間に始められる会話の数', 'int', '1〜200'),
]
INT_RANGES = {'LIVE_SESSION_MINUTES': (1, 15), 'LIVE_SESSIONS_PER_HOUR': (1, 200)}
MAX_LEN = 200


def is_admin(user=None):
    user = user or current_user()
    return bool(user) and user.get('role') in ADMIN_ROLES


def _fernet(app=None):
    key = ((app or current_app).config['SECRET_KEY'] or '').encode() + b'|concierge-settings'
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(key).digest()))


def encrypt(value, app=None):
    return 'enc:' + _fernet(app).encrypt(value.encode()).decode()


def decrypt(stored, app=None):
    """読めない（SECRET_KEY が変わった）ときは None"""
    if not stored.startswith('enc:'):
        return stored
    try:
        return _fernet(app).decrypt(stored[4:].encode()).decode()
    except InvalidToken:
        return None


def _db(app=None):
    return (app or current_app).extensions['concierge_db']


def effective_config(app=None):
    """環境変数（app.config）に、画面で保存した設定を重ねたもの"""
    app = app or current_app
    cfg = dict(app.config)
    for key, value in _db(app).get_settings().items():
        if value in (None, ''):
            continue
        if key == 'GEMINI_API_KEY':
            value = decrypt(value, app)
            if value is None:
                continue
        elif key in INT_RANGES:
            try:
                value = int(value)
            except ValueError:
                continue
        cfg[key] = value
    return cfg


def _mask(value):
    return '●●●●' + value[-4:] if value else ''


def _csrf_token():
    if not session.get('csrf'):
        session['csrf'] = secrets.token_urlsafe(24)
    return session['csrf']


@bp.route('/settings', methods=['GET', 'POST'])
@login_required
def edit():
    if not is_admin():
        abort(403)
    db = _db()
    stored = db.get_settings()
    errors = []
    if request.method == 'POST':
        expected = session.get('csrf') or ''
        if not expected or not secrets.compare_digest(request.form.get('csrf', ''), expected):
            abort(403)
        values = {}
        for key, label, kind, _help in FIELDS:
            raw = (request.form.get(key) or '').strip()
            if kind == 'secret':
                if request.form.get(key + '_clear') == '1':
                    values[key] = ''
                elif raw:
                    if len(raw) > MAX_LEN or any(c.isspace() for c in raw):
                        errors.append('API キーの形が正しくありません')
                    else:
                        values[key] = encrypt(raw)
                continue          # 空なら今の値のまま
            if len(raw) > MAX_LEN:
                errors.append(f'{label}が長すぎます')
                continue
            if kind == 'int' and raw:
                lo, hi = INT_RANGES[key]
                if not raw.isdigit() or not lo <= int(raw) <= hi:
                    errors.append(f'{label}は {lo}〜{hi} の数字で入れてください')
                    continue
            if kind == 'voice' and raw and raw not in VOICES:
                errors.append('声を一覧から選んでください')
                continue
            values[key] = raw
        if not errors:
            user = current_user()
            db.save_settings(values, user.get('name') or user.get('sub'))
            flash('設定を保存しました')
            return redirect(url_for('settings.edit'))

    cfg = effective_config()
    env = current_app.config
    key_stored = stored.get('GEMINI_API_KEY') or ''
    key_unreadable = bool(key_stored) and decrypt(key_stored) is None
    return render_template(
        'settings.html', cfg=cfg, fields=FIELDS, voices=VOICES, errors=errors,
        stored={k: v for k, v in stored.items() if k != 'GEMINI_API_KEY'},
        env=env, csrf=_csrf_token(),
        key_mask=_mask(cfg.get('GEMINI_API_KEY')),
        key_source=('app' if key_stored and not key_unreadable else ('env' if env.get('GEMINI_API_KEY') else None)),
        key_unreadable=key_unreadable, updated=db.settings_updated())
