"""会話の記録（第3段階の点検・税理士の確認で使う）と、ログアウトの連絡の記録"""
import time
from datetime import datetime, timezone

from sqlalchemy import (Column, DateTime, Integer, MetaData, String, Table, Text,
                        create_engine, func, select)

metadata = MetaData()

conversations = Table(
    'concierge_conversations', metadata,
    Column('id', Integer, primary_key=True),
    Column('sub', String(100), nullable=False, index=True),       # セントラルの利用者 ID
    Column('user_name', String(200)),
    Column('tenant_id', String(50), index=True),                  # セントラルの法人 ID
    Column('tenant_name', String(200)),
    Column('store_id', String(50)),
    Column('model', String(100)),
    Column('started_at', DateTime(timezone=True), nullable=False),
    Column('ended_at', DateTime(timezone=True)),
)

messages = Table(
    'concierge_messages', metadata,
    Column('id', Integer, primary_key=True),
    Column('conversation_id', Integer, nullable=False, index=True),
    Column('role', String(20), nullable=False),                   # user / assistant
    Column('text', Text, nullable=False),
    Column('created_at', DateTime(timezone=True), nullable=False),
)

# 専門家 AI（Claude Code / Codex）に聞いた質問と答え（使いすぎの確認・点検のため）
expert_questions = Table(
    'concierge_expert_questions', metadata,
    Column('id', Integer, primary_key=True),
    Column('conversation_id', Integer, nullable=False, index=True),
    Column('sub', String(100), nullable=False, index=True),
    Column('tenant_id', String(50)),
    Column('expert', String(20), nullable=False),                 # claude / codex
    Column('question', Text, nullable=False),
    Column('answer', Text),
    Column('error', Text),                                        # 利用者に伝えた失敗の理由
    Column('seconds', Integer),
    Column('created_at', DateTime(timezone=True), nullable=False, index=True),
)

# セントラルから「ログアウトした」と知らされたログイン（バックチャネルログアウト）
revoked_logins = Table(
    'concierge_revoked_logins', metadata,
    Column('id', Integer, primary_key=True),
    Column('sid', String(200), index=True),
    Column('sub', String(100), index=True),
    Column('revoked_at', DateTime(timezone=True), nullable=False),
)


# 画面で変えた設定（キー = app.config の名前。API キーは暗号化して入れる）
settings = Table(
    'concierge_settings', metadata,
    Column('key', String(100), primary_key=True),
    Column('value', Text),
    Column('updated_at', DateTime(timezone=True)),
    Column('updated_by', String(200)),
)


def normalize_url(url):
    """postgresql:// は psycopg2 で使う（SQLAlchemy 2.1 の既定は psycopg 3 で、入れていない）"""
    for prefix in ('postgres://', 'postgresql://'):
        if url.startswith(prefix):
            return 'postgresql+psycopg2://' + url[len(prefix):]
    return url


def now():
    return datetime.now(timezone.utc)


def _as_utc(dt):
    if dt is not None and dt.tzinfo is None:   # SQLite はタイムゾーンを落とす
        return dt.replace(tzinfo=timezone.utc)
    return dt


class Database:
    def __init__(self, url):
        self.url = url = normalize_url(url)
        self.engine = create_engine(url, pool_pre_ping=True, future=True)
        self._ready = False

    def init(self, retries=15, wait=2):
        """DB の起動を待ってからテーブルを作る（docker compose で web が先に起動しても落ちないように）"""
        last = None
        for _ in range(retries):
            try:
                metadata.create_all(self.engine)
                self._ready = True
                return
            except Exception as e:   # noqa: BLE001  接続できるまで待つ
                last = e
                time.sleep(wait)
        raise last

    def ensure(self):
        if not self._ready:
            self.init(retries=1, wait=0)

    # 会話 -------------------------------------------------------------
    def start_conversation(self, user, model):
        self.ensure()
        with self.engine.begin() as c:
            r = c.execute(conversations.insert().values(
                sub=user['sub'], user_name=user.get('name'),
                tenant_id=_s(user.get('tenant_id')), tenant_name=user.get('tenant_name'),
                store_id=_s(user.get('store_id')), model=model, started_at=now()))
            return r.inserted_primary_key[0]

    def get_conversation(self, conversation_id):
        self.ensure()
        with self.engine.connect() as c:
            row = c.execute(select(conversations).where(conversations.c.id == conversation_id)).mappings().first()
            return dict(row) if row else None

    def add_message(self, conversation_id, role, text):
        self.ensure()
        with self.engine.begin() as c:
            c.execute(messages.insert().values(conversation_id=conversation_id, role=role,
                                               text=text, created_at=now()))

    def end_conversation(self, conversation_id):
        self.ensure()
        with self.engine.begin() as c:
            c.execute(conversations.update().where(conversations.c.id == conversation_id)
                      .where(conversations.c.ended_at.is_(None)).values(ended_at=now()))

    def count_recent_conversations(self, sub, since):
        self.ensure()
        with self.engine.connect() as c:
            return c.execute(select(func.count()).select_from(conversations)
                             .where(conversations.c.sub == sub)
                             .where(conversations.c.started_at >= since)).scalar_one()

    def list_messages(self, conversation_id):
        self.ensure()
        with self.engine.connect() as c:
            rows = c.execute(select(messages).where(messages.c.conversation_id == conversation_id)
                             .order_by(messages.c.id)).mappings().all()
            return [dict(r) for r in rows]

    def recent_conversations(self, sub, limit=20):
        self.ensure()
        with self.engine.connect() as c:
            rows = c.execute(select(conversations).where(conversations.c.sub == sub)
                             .order_by(conversations.c.id.desc()).limit(limit)).mappings().all()
            return [dict(r) for r in rows]

    # 専門家 AI -------------------------------------------------------
    def count_recent_expert_questions(self, sub, since):
        self.ensure()
        with self.engine.connect() as c:
            return c.execute(select(func.count()).select_from(expert_questions)
                             .where(expert_questions.c.sub == sub)
                             .where(expert_questions.c.created_at >= since)).scalar_one()

    def add_expert_question(self, conversation_id, user, expert, question, answer=None, error=None, seconds=None):
        self.ensure()
        with self.engine.begin() as c:
            c.execute(expert_questions.insert().values(
                conversation_id=conversation_id, sub=user['sub'], tenant_id=_s(user.get('tenant_id')),
                expert=expert, question=question, answer=answer, error=error, seconds=seconds, created_at=now()))

    def list_expert_questions(self, conversation_id):
        self.ensure()
        with self.engine.connect() as c:
            rows = c.execute(select(expert_questions).where(expert_questions.c.conversation_id == conversation_id)
                             .order_by(expert_questions.c.id)).mappings().all()
            return [dict(r) for r in rows]

    # 設定 -------------------------------------------------------------
    def get_settings(self):
        self.ensure()
        with self.engine.connect() as c:
            return {r.key: r.value for r in c.execute(select(settings.c.key, settings.c.value))}

    def save_settings(self, values, updated_by):
        self.ensure()
        with self.engine.begin() as c:
            existing = set(c.execute(select(settings.c.key)).scalars())
            for key, value in values.items():
                row = {'value': value, 'updated_at': now(), 'updated_by': updated_by}
                if key in existing:
                    c.execute(settings.update().where(settings.c.key == key).values(**row))
                else:
                    c.execute(settings.insert().values(key=key, **row))

    def settings_updated(self):
        """最後に設定を変えた日時と人"""
        self.ensure()
        with self.engine.connect() as c:
            row = c.execute(select(settings.c.updated_at, settings.c.updated_by)
                            .order_by(settings.c.updated_at.desc()).limit(1)).first()
            return {'at': _as_utc(row[0]), 'by': row[1]} if row else None

    # ログアウトの連絡 ---------------------------------------------------
    def revoke(self, sid=None, sub=None):
        self.ensure()
        with self.engine.begin() as c:
            c.execute(revoked_logins.insert().values(sid=sid, sub=sub, revoked_at=now()))

    def is_revoked(self, sid, sub, logged_in_at):
        """sid が無効にされたか、sub の全ログインがログイン後に無効にされたか"""
        self.ensure()
        with self.engine.connect() as c:
            if sid and c.execute(select(revoked_logins.c.id).where(revoked_logins.c.sid == sid)).first():
                return True
            if sub:
                rows = c.execute(select(revoked_logins.c.revoked_at)
                                 .where(revoked_logins.c.sub == sub)
                                 .where(revoked_logins.c.sid.is_(None))).scalars().all()
                for t in rows:
                    if logged_in_at is None or _as_utc(t) >= logged_in_at:
                        return True
        return False


def _s(v):
    return None if v is None else str(v)
