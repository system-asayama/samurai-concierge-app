"""アプリ上で変えられる設定（使う AI・API キー・声・キャラクター名など）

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
from .expert import EXPERTS

bp = Blueprint('settings', __name__)

# 設定を変えられる人（セントラルの role）
ADMIN_ROLES = ('system_admin', 'app_manager')

PROVIDERS = {'gemini': 'Gemini Live（Google）', 'openai': 'OpenAI Realtime'}
VOICES = {
    'GEMINI_VOICE': ['Puck', 'Charon', 'Kore', 'Fenrir', 'Aoede', 'Leda', 'Orus', 'Zephyr'],
    'OPENAI_VOICE': ['marin', 'cedar', 'alloy', 'ash', 'ballad', 'coral', 'echo', 'sage', 'shimmer', 'verse'],
}
# 各 AI の API キーの設定の名前
API_KEYS = {'gemini': 'GEMINI_API_KEY', 'openai': 'OPENAI_API_KEY'}

# (見出し, その見出しの項目)。項目は (設定の名前 = app.config のキー, 画面の名前, 種類, 説明)
SECTIONS = [
    ('使う AI', [
        ('AI_PROVIDER', '会話に使う AI', 'provider', 'API キーを入れた AI を選んでください。切り替えはすぐ反映されます'),
    ]),
    ('Gemini Live（Google）', [
        ('GEMINI_API_KEY', 'API キー', 'secret', 'Google AI Studio（aistudio.google.com）で作ったキー'),
        ('GEMINI_LIVE_MODEL', 'モデル', 'text', ''),
        ('GEMINI_VOICE', '声', 'voice', ''),
    ]),
    ('OpenAI Realtime', [
        ('OPENAI_API_KEY', 'API キー', 'secret', 'OpenAI のダッシュボード（platform.openai.com）で作ったキー'),
        ('OPENAI_REALTIME_MODEL', 'モデル', 'text', ''),
        ('OPENAI_VOICE', '声', 'voice', ''),
    ]),
    ('専門家 AI（くわしい質問）', [
        ('EXPERT_AI', '専門家 AI', 'expert',
         '込み入った質問を、セントラルログインのマイページ「AI 連携」で登録した Claude Code / Codex（定額プラン）に回します'),
        ('EXPERT_MODEL', 'モデル（空なら既定）', 'text', '例：Claude Code は sonnet / opus、Codex は gpt-5.5 など'),
        ('EXPERT_TIMEOUT', '答えを待つ時間（秒）', 'int', '20〜150'),
        ('EXPERT_PER_HOUR', '1 人が 1 時間に聞ける数', 'int', '1〜100'),
    ]),
    ('キャラクター・会話', [
        ('CHARACTER_NAME', 'キャラクターの名前', 'text', ''),
        ('OFFICE_NAME', '事務所の名前', 'text', 'AI が「〇〇の音声アシスタントです」と名乗るときに使います'),
        ('LIVE_SESSION_MINUTES', '1 回の会話の上限（分）', 'int', '1〜15'),
        ('LIVE_SESSIONS_PER_HOUR', '1 人が 1 時間に始められる会話の数', 'int', '1〜200'),
    ]),
]
FIELDS = [f for _title, fields in SECTIONS for f in fields]
SECRET_KEYS = [key for key, _l, kind, _h in FIELDS if kind == 'secret']
INT_RANGES = {'LIVE_SESSION_MINUTES': (1, 15), 'LIVE_SESSIONS_PER_HOUR': (1, 200),
              'EXPERT_TIMEOUT': (20, 150), 'EXPERT_PER_HOUR': (1, 100)}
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
        if key in SECRET_KEYS:
            value = decrypt(value, app)
            if value is None:
                continue
        elif key in INT_RANGES:
            try:
                value = int(value)
            except ValueError:
                continue
        cfg[key] = value
    if cfg.get('AI_PROVIDER') not in PROVIDERS:
        cfg['AI_PROVIDER'] = 'gemini'
    if cfg.get('EXPERT_AI') not in EXPERTS:
        cfg['EXPERT_AI'] = 'off'
    return cfg


def api_key(cfg):
    """選んでいる AI の API キー（無ければ空）"""
    return cfg.get(API_KEYS[cfg['AI_PROVIDER']]) or ''


def _mask(value):
    return '●●●●' + value[-4:] if value else ''


def _csrf_token():
    if not session.get('csrf'):
        session['csrf'] = secrets.token_urlsafe(24)
    return session['csrf']


def _read_form():
    values, errors = {}, []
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
        if kind == 'voice' and raw and raw not in VOICES[key]:
            errors.append('声を一覧から選んでください')
            continue
        if kind == 'provider' and raw and raw not in PROVIDERS:
            errors.append('使う AI を一覧から選んでください')
            continue
        if kind == 'expert' and raw and raw not in EXPERTS:
            errors.append('専門家 AI を一覧から選んでください')
            continue
        values[key] = raw
    return values, errors


@bp.route('/settings', methods=['GET', 'POST'])
@login_required
def edit():
    if not is_admin():
        abort(403)
    db = _db()
    errors = []
    if request.method == 'POST':
        expected = session.get('csrf') or ''
        if not expected or not secrets.compare_digest(request.form.get('csrf', ''), expected):
            abort(403)
        values, errors = _read_form()
        if not errors:
            user = current_user()
            db.save_settings(values, user.get('name') or user.get('sub'))
            cfg = effective_config()
            if not api_key(cfg):
                flash(f'保存しました。ただし {PROVIDERS[cfg["AI_PROVIDER"]]} の API キーがまだ無いので、'
                      '会話を始められません')
            else:
                flash('設定を保存しました')
            return redirect(url_for('settings.edit'))

    stored = db.get_settings()
    cfg = effective_config()
    env = current_app.config
    keys = {}
    for key in SECRET_KEYS:
        saved = stored.get(key) or ''
        unreadable = bool(saved) and decrypt(saved) is None
        source = 'app' if saved and not unreadable else ('env' if env.get(key) else None)
        keys[key] = {'source': source, 'mask': _mask(cfg.get(key)), 'unreadable': unreadable}
    return render_template(
        'settings.html', cfg=cfg, sections=SECTIONS, voices=VOICES, providers=PROVIDERS, experts=EXPERTS, errors=errors,
        stored={k: v for k, v in stored.items() if k not in SECRET_KEYS},
        env=env, csrf=_csrf_token(), keys=keys, updated=db.settings_updated())
