import json
import time

import pytest
from authlib.jose import JsonWebKey, jwt

from concierge import create_app, live

H = {'X-Requested-With': 'concierge'}


def make_app(tmp_path, **over):
    cfg = {'TESTING': True, 'DATABASE_URL': f'sqlite:///{tmp_path}/t.db', 'DEV_LOGIN': True,
           'OIDC_ISSUER': '', 'OIDC_CLIENT_ID': '', 'OIDC_CLIENT_SECRET': '',
           'GEMINI_API_KEY': 'test-key', 'SECRET_KEY': 'x', 'LIVE_SESSIONS_PER_HOUR': 3}
    cfg.update(over)
    return create_app(cfg)


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(live, 'create_ephemeral_token',
                        lambda cfg, user: ('auth_tokens/abc', __import__('datetime').datetime(2030, 1, 1)))
    return make_app(tmp_path)


@pytest.fixture
def client(app):
    c = app.test_client()
    c.get('/login')
    return c


def test_setup_page_returns_200_when_not_configured(tmp_path):
    c = make_app(tmp_path, DEV_LOGIN=False).test_client()
    assert c.get('/').status_code == 200
    assert 'セントラルログインの設定' in c.get('/').get_data(as_text=True)
    assert c.get('/healthz').json == {'ok': True}


def test_talk_page_after_login(client):
    html = client.get('/').get_data(as_text=True)
    assert 'id="talk"' in html and '株式会社サンプル' in html


def test_api_requires_login(app):
    assert app.test_client().post('/api/live/start', headers=H).status_code == 401


def test_api_rejects_cross_site(client):
    assert client.post('/api/live/start').status_code == 403
    r = client.post('/api/live/start', headers={**H, 'Origin': 'https://evil.example'})
    assert r.status_code == 403


def test_start_returns_token_and_locked_setup(client):
    r = client.post('/api/live/start', headers={**H, 'Origin': 'http://localhost'})
    assert r.status_code == 200, r.json
    j = r.json
    assert j['token'] == 'auth_tokens/abc'
    assert 'test-key' not in json.dumps(j)          # API キーはブラウザに渡さない
    setup = j['setup']
    assert setup['generationConfig']['responseModalities'] == ['AUDIO']
    assert setup['tools'][0]['functionDeclarations'][0]['name'] == 'set_expression'
    assert '開発 太郎' in setup['systemInstruction']['parts'][0]['text']


def test_rate_limit(client):
    for _ in range(3):
        assert client.post('/api/live/start', headers=H).status_code == 200
    assert client.post('/api/live/start', headers=H).status_code == 429


def test_messages_saved_and_owned(app, client):
    cid = client.post('/api/live/start', headers=H).json['conversation_id']
    assert client.post(f'/api/conversations/{cid}/messages', headers=H,
                       json={'role': 'user', 'text': 'こんにちは'}).status_code == 200
    assert client.post(f'/api/conversations/{cid}/messages', headers=H,
                       json={'role': 'system', 'text': 'x'}).status_code == 400
    assert client.post(f'/api/conversations/{cid}/end', headers=H).status_code == 200
    assert 'こんにちは' in client.get('/history').get_data(as_text=True)

    # 別の利用者の会話には書けない
    db = app.extensions['concierge_db']
    other = db.start_conversation({'sub': 'employee:9'}, 'm')
    assert client.post(f'/api/conversations/{other}/messages', headers=H,
                       json={'role': 'user', 'text': 'x'}).status_code == 404


def test_missing_gemini_key(tmp_path):
    c = make_app(tmp_path, GEMINI_API_KEY='').test_client()
    c.get('/login')
    assert c.post('/api/live/start', headers=H).status_code == 503


def test_twelve_expressions():
    assert len(live.EXPRESSIONS) == 12 and len(set(live.EXPRESSIONS)) == 12


def test_ephemeral_token_request_is_valid(monkeypatch):
    """SDK に渡す設定が正しく組み立てられ、送る中身にモデル・指示・関数が固定されること"""
    from google.genai import _common, _tokens_converters as tc, types
    sent = {}

    class FakeTokens:
        def create(self, config):
            class C:
                vertexai = False
            d = tc._CreateAuthTokenParameters_to_mldev(
                api_client=C(), from_object=types.CreateAuthTokenParameters(config=config))
            sent.update(_common.convert_to_dict(d))
            return types.AuthToken(name='auth_tokens/xyz')

    class FakeClient:
        def __init__(self, **kw):
            self.auth_tokens = FakeTokens()

    import google.genai
    monkeypatch.setattr(google.genai, 'Client', FakeClient)
    from concierge.config import Config
    cfg = {k: getattr(Config, k) for k in dir(Config) if k.isupper()}
    name, _ = live.create_ephemeral_token(cfg, {'name': '山田', 'tenant_name': '山田商店'})
    assert name == 'auth_tokens/xyz'
    setup = sent['bidiGenerateContentSetup']['setup']
    assert sent['uses'] == 1
    assert setup['model'] == 'models/' + Config.GEMINI_LIVE_MODEL
    assert '山田商店' in setup['systemInstruction']['parts'][0]['text']
    assert setup['tools'][0]['functionDeclarations'][0]['name'] == 'set_expression'
    assert 'fieldMask' not in sent or sent['fieldMask'] in (None, [])


# --- セントラルログイン（バックチャネルログアウト） -----------------------------

ISS, AUD = 'https://login.example.com', 'concierge-client'


@pytest.fixture
def oidc_app(tmp_path, monkeypatch):
    app = make_app(tmp_path, DEV_LOGIN=False, OIDC_ISSUER=ISS, OIDC_CLIENT_ID=AUD, OIDC_CLIENT_SECRET='s')
    key = JsonWebKey.generate_key('RSA', 2048, is_private=True, options={'kid': 'k1'})
    from concierge.auth import oauth
    monkeypatch.setattr(oauth.central, 'fetch_jwk_set', lambda *a, **k: {'keys': [key.as_dict(is_private=False)]})
    app.test_key = key
    return app


def _logout_token(key, **over):
    claims = {'iss': ISS, 'aud': AUD, 'iat': int(time.time()), 'jti': 'j1', 'sub': 'admin:1', 'sid': 'S1',
              'events': {'http://schemas.openid.net/event/backchannel-logout': {}}}
    claims.update(over)
    return jwt.encode({'alg': 'RS256', 'kid': 'k1'}, claims, key).decode()


def _login_as(client, sid):
    with client.session_transaction() as s:
        s['user'] = {'sub': 'admin:1', 'sid': sid, 'name': 'A'}
        s['logged_in_at'] = time.time()


def test_backchannel_logout_revokes_session(oidc_app):
    c = oidc_app.test_client()
    _login_as(c, 'S1')
    assert 'id="talk"' in c.get('/').get_data(as_text=True)
    r = c.post('/auth/backchannel-logout', data={'logout_token': _logout_token(oidc_app.test_key)})
    assert r.status_code == 200
    assert c.get('/history').status_code == 302          # ログアウトされている


def test_backchannel_logout_rejects_bad_tokens(oidc_app):
    c = oidc_app.test_client()
    other = JsonWebKey.generate_key('RSA', 2048, is_private=True, options={'kid': 'k1'})
    for tok in (_logout_token(other), _logout_token(oidc_app.test_key, aud='other'),
                _logout_token(oidc_app.test_key, events={}), _logout_token(oidc_app.test_key, nonce='n')):
        assert c.post('/auth/backchannel-logout', data={'logout_token': tok}).status_code == 400
    _login_as(c, 'S1')
    assert c.get('/history').status_code == 200          # まだログインしている


def test_login_redirects_to_central(oidc_app, monkeypatch):
    from concierge.auth import oauth
    monkeypatch.setattr(oauth.central, 'load_server_metadata',
                        lambda: {'authorization_endpoint': ISS + '/oidc/authorize', 'issuer': ISS})
    r = oidc_app.test_client().get('/login?next=//evil.com')
    assert r.status_code == 302 and r.location.startswith(ISS + '/oidc/authorize')


def test_base_character_image_is_offered(client):
    """static/character/base.* があれば、画面にその絵を渡す（表情はその絵に重ねて作る）"""
    html = client.get('/').get_data(as_text=True)
    assert 'character/base.webp' in html


def test_postgres_url_uses_psycopg2():
    from concierge.db import normalize_url
    assert normalize_url('postgresql://a:b@db:5432/x') == 'postgresql+psycopg2://a:b@db:5432/x'
    assert normalize_url('postgres://a:b@db/x') == 'postgresql+psycopg2://a:b@db/x'
    assert normalize_url('sqlite:///x.db') == 'sqlite:///x.db'


# 設定画面 ----------------------------------------------------------------

def login_as(app, role):
    c = app.test_client()
    with c.session_transaction() as s:
        s['user'] = {'sub': f'admin:{role}', 'name': '管理 花子', 'role': role, 'tenant_id': '1',
                     'tenant_name': '株式会社サンプル'}
        s['logged_in_at'] = time.time()
    return c


def csrf_of(c):
    c.get('/settings')
    with c.session_transaction() as s:
        return s['csrf']


def test_settings_only_for_admins(app):
    assert login_as(app, 'tenant_admin').get('/settings').status_code == 403
    assert login_as(app, 'employee').post('/settings', data={}).status_code == 403
    for role in ('system_admin', 'app_manager'):
        assert login_as(app, role).get('/settings').status_code == 200
    # 管理者にだけ「設定」のリンクが出る
    assert '/settings' not in login_as(app, 'tenant_admin').get('/').get_data(as_text=True)
    assert '/settings' in login_as(app, 'app_manager').get('/').get_data(as_text=True)


def test_settings_requires_csrf(app):
    c = login_as(app, 'system_admin')
    assert c.post('/settings', data={'CHARACTER_NAME': 'x'}).status_code == 403


def test_api_key_saved_encrypted_and_used(tmp_path, monkeypatch):
    seen = {}

    def fake_token(cfg, user):
        seen['key'] = cfg['GEMINI_API_KEY']
        seen['voice'] = cfg['GEMINI_VOICE']
        return 'auth_tokens/abc', __import__('datetime').datetime(2030, 1, 1)

    monkeypatch.setattr(live, 'create_ephemeral_token', fake_token)
    app = make_app(tmp_path, GEMINI_API_KEY='')
    c = login_as(app, 'system_admin')
    # キーが無いと会話を始められない
    assert c.post('/api/live/start', headers=H).status_code == 503

    r = c.post('/settings', data={'csrf': csrf_of(c), 'GEMINI_API_KEY': 'AIzaSECRET1234',
                                  'GEMINI_VOICE': 'Kore', 'CHARACTER_NAME': 'ござる丸'})
    assert r.status_code == 302
    html = c.get('/settings').get_data(as_text=True)
    assert 'AIzaSECRET1234' not in html and '●●●●1234' in html   # 画面には末尾だけ
    stored = app.extensions['concierge_db'].get_settings()
    assert stored['GEMINI_API_KEY'].startswith('enc:') and 'AIzaSECRET1234' not in stored['GEMINI_API_KEY']

    j = c.post('/api/live/start', headers=H).json
    assert seen == {'key': 'AIzaSECRET1234', 'voice': 'Kore'}
    assert 'AIzaSECRET1234' not in json.dumps(j)
    assert 'ござる丸' in j['setup']['systemInstruction']['parts'][0]['text']

    # 空で保存してもキーは残る。消すときはチェックを入れる
    c.post('/settings', data={'csrf': csrf_of(c), 'GEMINI_API_KEY': ''})
    assert app.extensions['concierge_db'].get_settings()['GEMINI_API_KEY'].startswith('enc:')
    c.post('/settings', data={'csrf': csrf_of(c), 'GEMINI_API_KEY_clear': '1'})
    assert c.post('/api/live/start', headers=H).status_code == 503


def test_settings_validation_and_env_fallback(app):
    c = login_as(app, 'app_manager')
    html = c.post('/settings', data={'csrf': csrf_of(c), 'LIVE_SESSION_MINUTES': '99',
                                     'GEMINI_VOICE': 'Nobody'}).get_data(as_text=True)
    assert '1〜15' in html and '声を一覧から' in html
    assert 'LIVE_SESSION_MINUTES' not in app.extensions['concierge_db'].get_settings()
    # 環境変数のキー（test-key）は、画面で何も入れなければそのまま使われる
    assert 'サーバーの設定を使用中' in html


def test_unreadable_key_after_secret_change(tmp_path):
    app = make_app(tmp_path, GEMINI_API_KEY='')
    c = login_as(app, 'system_admin')
    c.post('/settings', data={'csrf': csrf_of(c), 'GEMINI_API_KEY': 'AIzaOLD0000'})
    app2 = make_app(tmp_path, GEMINI_API_KEY='', SECRET_KEY='changed')
    c2 = login_as(app2, 'system_admin')
    assert c2.post('/api/live/start', headers=H).status_code == 503
    assert '読めなくなっています' in c2.get('/settings').get_data(as_text=True)


# OpenAI Realtime ---------------------------------------------------------

class FakeResp:
    def __init__(self, status, body):
        self.status_code, self._body = status, body
        self.text = json.dumps(body)

    def json(self):
        return self._body


def test_openai_selected_in_settings(tmp_path, monkeypatch):
    import requests
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append({'url': url, 'headers': headers, 'json': json})
        return FakeResp(200, {'value': 'ek_temp123', 'expires_at': 1900000000, 'session': {}})

    monkeypatch.setattr(requests, 'post', fake_post)
    app = make_app(tmp_path, GEMINI_API_KEY='')
    c = login_as(app, 'system_admin')

    # OpenAI を選んでもキーが無ければ始められない
    r = c.post('/settings', data={'csrf': csrf_of(c), 'AI_PROVIDER': 'openai'}, follow_redirects=True)
    assert 'OpenAI Realtime の API キーがまだ無い' in r.get_data(as_text=True)
    assert c.post('/api/live/start', headers=H).status_code == 503
    assert 'OpenAI Realtime の API キーがまだです' not in c.get('/').get_data(as_text=True)  # 文言は JS 側
    assert 'data-ai-ready="0"' in c.get('/').get_data(as_text=True)

    c.post('/settings', data={'csrf': csrf_of(c), 'AI_PROVIDER': 'openai', 'OPENAI_API_KEY': 'sk-proj-SECRET9876',
                              'OPENAI_VOICE': 'cedar'})
    assert 'data-ai-ready="1"' in c.get('/').get_data(as_text=True)
    stored = app.extensions['concierge_db'].get_settings()
    assert stored['OPENAI_API_KEY'].startswith('enc:') and 'SECRET9876' not in stored['OPENAI_API_KEY']

    r = c.post('/api/live/start', headers=H)
    assert r.status_code == 200, r.json
    j = r.json
    assert j['provider'] == 'openai' and j['token'] == 'ek_temp123'
    assert j['url'] == 'wss://api.openai.com/v1/realtime?model=gpt-realtime-2.1'
    assert 'sk-proj-SECRET9876' not in json.dumps(j)          # API キーはブラウザに渡さない

    call = calls[-1]
    assert call['url'] == 'https://api.openai.com/v1/realtime/client_secrets'
    assert call['headers']['Authorization'] == 'Bearer sk-proj-SECRET9876'
    sess = call['json']['session']
    assert sess['type'] == 'realtime' and sess['model'] == 'gpt-realtime-2.1'
    assert sess['audio']['output']['voice'] == 'cedar'
    assert sess['audio']['input']['format'] == {'type': 'audio/pcm', 'rate': 24000}
    tool = sess['tools'][0]
    assert tool['type'] == 'function' and tool['name'] == 'set_expression'
    assert tool['parameters']['type'] == 'object'
    assert tool['parameters']['properties']['expression']['type'] == 'string'
    assert '開発' not in sess['instructions'] and '管理 花子' in sess['instructions']
    assert call['json']['expires_after']['seconds'] <= 600

    conv = app.extensions['concierge_db'].get_conversation(j['conversation_id'])
    assert conv['model'] == 'openai:gpt-realtime-2.1'


def test_openai_error_is_502_and_key_not_leaked(tmp_path, monkeypatch, caplog):
    import requests
    monkeypatch.setattr(requests, 'post',
                        lambda *a, **k: FakeResp(401, {'error': {'message': 'Incorrect API key'}}))
    app = make_app(tmp_path, AI_PROVIDER='openai', OPENAI_API_KEY='sk-bad-LEAKCHECK')
    c = login_as(app, 'app_manager')
    r = c.post('/api/live/start', headers=H)
    assert r.status_code == 502
    assert 'LEAKCHECK' not in r.get_data(as_text=True) and 'LEAKCHECK' not in caplog.text


def test_voice_must_match_provider(app):
    c = login_as(app, 'system_admin')
    html = c.post('/settings', data={'csrf': csrf_of(c), 'OPENAI_VOICE': 'Puck'}).get_data(as_text=True)
    assert '声を一覧から' in html
    html = c.post('/settings', data={'csrf': csrf_of(c), 'AI_PROVIDER': 'claude'}).get_data(as_text=True)
    assert '使う AI を一覧から' in html
