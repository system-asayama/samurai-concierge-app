"""SAMURAI コンシェルジュ：声で話しかけられる AI アシスタント（第1段階）"""
import logging
import time
from datetime import datetime, timedelta, timezone

from flask import Flask, current_app, jsonify, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

from . import expert, live
from .auth import current_user, init_auth, login_required, oidc_configured
from .config import Config
from .db import Database
from .settings import PROVIDERS, api_key, bp as settings_bp, effective_config, is_admin

log = logging.getLogger(__name__)

MAX_TEXT = 4000


def create_app(overrides=None, init_db=True):
    app = Flask(__name__)
    app.config.from_object(Config)
    if overrides:
        app.config.update(overrides)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db = Database(app.config['DATABASE_URL'])
    app.extensions['concierge_db'] = db
    if init_db:
        try:
            db.init()
        except Exception:   # noqa: BLE001  DB がまだ無くても起動はする（最初のリクエストで作り直す）
            log.exception('DB の準備に失敗しました')

    init_auth(app)
    app.register_blueprint(settings_bp)

    @app.after_request
    def _headers(resp):
        resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
        resp.headers.setdefault('Referrer-Policy', 'same-origin')
        resp.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
        # マイクはこのサイトだけで使う
        resp.headers.setdefault('Permissions-Policy', 'microphone=(self), camera=()')
        return resp

    @app.route('/healthz')
    def healthz():
        return jsonify(ok=True)

    @app.route('/')
    def index():
        user = current_user()
        if not user:
            if not oidc_configured() and not current_app.config['DEV_LOGIN']:
                return render_template('setup.html'), 200
            return render_template('welcome.html', cfg=effective_config(), images=_character_images())
        cfg = effective_config()
        return render_template(
            'talk.html', user=user, cfg=cfg,
            images=_character_images(), can_switch=oidc_configured(),
            ai_ready=bool(api_key(cfg)), provider=cfg['AI_PROVIDER'],
            provider_name=PROVIDERS[cfg['AI_PROVIDER']], is_admin=is_admin(user),
            expert_name=expert.EXPERTS[cfg['EXPERT_AI']] if expert.enabled(cfg) else '')

    @app.route('/api/live/start', methods=['POST'])
    @login_required
    def live_start():
        """会話を始める：一時トークンとセッション設定を返す"""
        _require_same_origin()
        cfg = effective_config()
        user = current_user()
        if not api_key(cfg):
            return jsonify(error=f"{PROVIDERS[cfg['AI_PROVIDER']]} の API キーが設定されていません。"
                                 '管理者に連絡してください'), 503
        since = datetime.now(timezone.utc) - timedelta(hours=1)
        if db.count_recent_conversations(user['sub'], since) >= cfg['LIVE_SESSIONS_PER_HOUR']:
            return jsonify(error='短い時間に会話を始めすぎています。少し時間をおいてください'), 429
        try:
            started = live.start_session(cfg, user)
        except Exception:   # noqa: BLE001
            log.exception('AI の一時トークンを作れませんでした（%s）', cfg['AI_PROVIDER'])
            return jsonify(error='AI に接続できませんでした。少し時間をおいてもう一度お試しください'), 502
        conversation_id = db.start_conversation(user, f"{started['provider']}:{started['model']}")
        return jsonify(conversation_id=conversation_id, max_minutes=cfg['LIVE_SESSION_MINUTES'], **started)

    @app.route('/api/conversations/<int:conversation_id>/messages', methods=['POST'])
    @login_required
    def add_message(conversation_id):
        """会話の文字起こしを 1 発言ずつ保存する（あとで点検・確認するため）"""
        _require_same_origin()
        conv = _own_conversation(conversation_id)
        if conv is None:
            return jsonify(error='見つかりません'), 404
        data = request.get_json(silent=True) or {}
        role = data.get('role')
        text = (data.get('text') or '').strip()
        if role not in ('user', 'assistant') or not text:
            return jsonify(error='role と text が必要です'), 400
        db.add_message(conversation_id, role, text[:MAX_TEXT])
        return jsonify(ok=True)

    @app.route('/api/conversations/<int:conversation_id>/expert', methods=['POST'])
    @login_required
    def ask_expert(conversation_id):
        """音声の AI が ask_expert を呼んだとき、画面から届く。専門家 AI（Claude Code / Codex）に聞いて答えを返す。
        失敗しても 200 で {error} を返す（音声の AI がその理由を相手に伝える）"""
        _require_same_origin()
        conv = _own_conversation(conversation_id)
        if conv is None or conv.get('ended_at'):
            return jsonify(error='見つかりません'), 404
        cfg = effective_config()
        if not expert.enabled(cfg):
            return jsonify(error='専門家 AI は使わない設定です')
        question = ((request.get_json(silent=True) or {}).get('question') or '').strip()
        if not question:
            return jsonify(error='質問が空です')
        question = question[:expert.MAX_QUESTION]
        user = current_user()
        since = datetime.now(timezone.utc) - timedelta(hours=1)
        if db.count_recent_expert_questions(user['sub'], since) >= cfg['EXPERT_PER_HOUR']:
            return jsonify(error='短い時間にたくさん質問したため、専門家 AI はしばらく使えません')
        kind, t0 = cfg['EXPERT_AI'], time.monotonic()
        answer, error = None, None
        try:
            answer = expert.ask(cfg, user, question)
        except expert.ExpertError as e:
            error = str(e)
        except Exception:   # noqa: BLE001
            log.exception('専門家 AI（%s）に聞けませんでした', kind)
            error = '専門家 AI につながりませんでした。少し時間をおいてもう一度お試しください'
        db.add_expert_question(conversation_id, user, kind, question, answer=answer, error=error,
                               seconds=int(time.monotonic() - t0))
        if error:
            return jsonify(error=error)
        return jsonify(answer=answer, expert=expert.EXPERTS[kind])

    @app.route('/api/conversations/<int:conversation_id>/end', methods=['POST'])
    @login_required
    def end_conversation(conversation_id):
        _require_same_origin()
        if _own_conversation(conversation_id) is None:
            return jsonify(error='見つかりません'), 404
        db.end_conversation(conversation_id)
        return jsonify(ok=True)

    @app.route('/history')
    @login_required
    def history():
        user = current_user()
        convs = db.recent_conversations(user['sub'])
        for c in convs:
            c['messages'] = db.list_messages(c['id'])
            c['expert_questions'] = db.list_expert_questions(c['id'])
        return render_template('history.html', user=user, conversations=convs, cfg=effective_config())

    @app.errorhandler(403)
    def _forbidden(_e):
        if request.path.startswith('/api/'):
            return jsonify(error='この操作はできません'), 403
        return 'この画面はシステム管理者・アプリ管理者だけが使えます', 403

    def _own_conversation(conversation_id):
        conv = db.get_conversation(conversation_id)
        if not conv or conv['sub'] != current_user()['sub']:
            return None
        return conv

    return app


IMAGE_EXTS = ('.png', '.webp', '.jpg', '.jpeg', '.gif', '.svg')


def _character_images():
    """static/character/<表情>.<拡張子> にある絵の URL（無い表情は画面の SVG で描く）"""
    import os
    from flask import url_for
    folder = os.path.join(current_app.static_folder, 'character')
    found = {}
    if os.path.isdir(folder):
        for f in sorted(os.listdir(folder)):
            stem, ext = os.path.splitext(f)
            if ext.lower() in IMAGE_EXTS and (stem in live.EXPRESSIONS or stem == 'base') and stem not in found:
                found[stem] = url_for('static', filename='character/' + f)
    return found


def _require_same_origin():
    """API はこのサイトの画面からだけ受け付ける（ほかのサイトからの送信を防ぐ）"""
    from flask import abort
    if request.headers.get('X-Requested-With') != 'concierge':
        abort(403)
    from urllib.parse import urlsplit
    origin = request.headers.get('Origin')
    # nginx が X-Forwarded-Proto を付けない構成でも動くよう、スキームではなくホストで比べる
    if origin and urlsplit(origin).netloc != request.host:
        abort(403)
