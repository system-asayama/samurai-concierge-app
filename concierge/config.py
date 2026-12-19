"""設定（すべて環境変数で変えられる。一覧は README を参照）"""
import hashlib
import hmac
import os


def _int(name, default):
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _secret_key():
    if os.environ.get('SECRET_KEY'):
        return os.environ['SECRET_KEY']
    # SECRET_KEY が無ければ、クライアントシークレットから作る（どのプロセスでも同じ値になる）
    if os.environ.get('OIDC_CLIENT_SECRET'):
        return hmac.new(os.environ['OIDC_CLIENT_SECRET'].encode(), b'samurai-concierge-session',
                        hashlib.sha256).hexdigest()
    return 'dev-only-change-me'


class Config:
    SECRET_KEY = _secret_key()
    DATABASE_URL = os.environ.get('DATABASE_URL') or 'sqlite:///concierge.db'

    # セントラルログイン（central-login-system の OIDC）
    OIDC_ISSUER = (os.environ.get('OIDC_ISSUER') or '').rstrip('/')
    OIDC_CLIENT_ID = os.environ.get('OIDC_CLIENT_ID') or ''
    OIDC_CLIENT_SECRET = os.environ.get('OIDC_CLIENT_SECRET') or ''
    # 手元で試すときだけ 1。セントラルログインを通さず、仮の利用者でログインする（本番では使わない）
    DEV_LOGIN = os.environ.get('DEV_LOGIN') == '1'
    # central-login-system の AVAILABLE_APPS に登録した name
    APP_NAME = os.environ.get('APP_NAME') or 'concierge'

    # Gemini Live
    GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY') or ''
    GEMINI_LIVE_MODEL = os.environ.get('GEMINI_LIVE_MODEL') or 'gemini-3.1-flash-live-preview'
    # Gemini の既定の声（Puck / Charon / Kore / Fenrir / Aoede / Leda / Orus / Zephyr など）
    GEMINI_VOICE = os.environ.get('GEMINI_VOICE') or 'Puck'
    # OpenAI Realtime（設定画面で「使う AI」を OpenAI にしたとき）
    AI_PROVIDER = os.environ.get('AI_PROVIDER') or 'gemini'          # gemini / openai
    OPENAI_API_KEY = os.environ.get('OPENAI_API_KEY') or ''
    OPENAI_REALTIME_MODEL = os.environ.get('OPENAI_REALTIME_MODEL') or 'gpt-realtime-2.1'
    OPENAI_VOICE = os.environ.get('OPENAI_VOICE') or 'marin'
    # 相手の声の文字起こしに使うモデル
    OPENAI_TRANSCRIBE_MODEL = os.environ.get('OPENAI_TRANSCRIBE_MODEL') or 'gpt-transcribe'
    # 専門家 AI（くわしい質問を回す先）。off 使わない / claude（Claude Code）/ codex（Codex）。
    # トークンはセントラルログインのマイページで登録したものを、その都度受け取って使う
    EXPERT_AI = os.environ.get('EXPERT_AI') or 'off'
    EXPERT_MODEL = os.environ.get('EXPERT_MODEL') or ''          # 空なら CLI の既定のモデル
    EXPERT_TIMEOUT = _int('EXPERT_TIMEOUT', 90)                  # 秒
    EXPERT_PER_HOUR = _int('EXPERT_PER_HOUR', 10)                # 1 人が 1 時間に聞ける数
    CLAUDE_BIN = os.environ.get('CLAUDE_BIN') or 'claude'
    CODEX_BIN = os.environ.get('CODEX_BIN') or 'codex'
    # 1 回の会話（接続）の長さの上限（分）。音声の Live セッションは 15 分程度が上限
    LIVE_SESSION_MINUTES = _int('LIVE_SESSION_MINUTES', 15)
    # 1 人が 1 時間に始められる会話の数（API の使いすぎを防ぐ）
    LIVE_SESSIONS_PER_HOUR = _int('LIVE_SESSIONS_PER_HOUR', 20)

    # キャラクター
    CHARACTER_NAME = os.environ.get('CHARACTER_NAME') or 'サムライくん'
    OFFICE_NAME = os.environ.get('OFFICE_NAME') or '会計事務所'

    # セッション（セントラルの操作なし 120 分以下にする）
    PERMANENT_SESSION_LIFETIME = _int('SESSION_MINUTES', 120) * 60
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_SECURE = os.environ.get('SESSION_COOKIE_SECURE') == '1'
    PREFERRED_URL_SCHEME = os.environ.get('PREFERRED_URL_SCHEME') or 'https'
