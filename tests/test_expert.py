"""専門家 AI（Claude Code / Codex）に聞く ask_expert

CLI の代わりに、受け取ったものを書き出すだけのスクリプトを使う。セントラルは requests.get を差し替える。
"""
import json
import os
import stat

import pytest

from concierge import expert, live
from tests.test_app import FakeResp, H, csrf_of, login_as, make_app

TOK_C = 'sk-ant-oat01-' + 'A' * 40
TOK_X = 'at-' + 'B' * 40

FAKE_CLI = r'''#!/bin/sh
# 受け取った引数・環境変数・質問を書き出し、答えを返す
{ echo "ARGS:$*"; env | sort; echo "PWD:$(pwd)"; echo "STDIN:"; cat; } > "$EXPERT_LOG_DIR/{name}.log" 2>/dev/null
case "$*" in *exec*) ;; *) echo "ぼくの答え（Claude）"; exit 0;; esac
# codex: -o の次のファイルに答えを書く
out=""; prev=""
for a in "$@"; do [ "$prev" = "-o" ] && out="$a"; prev="$a"; done
echo "途中のログ"
echo "ぼくの答え（Codex）" > "$out"
'''


@pytest.fixture
def clis(tmp_path, monkeypatch):
    logs = tmp_path / 'logs'
    logs.mkdir()
    paths = {}
    for name in ('claude', 'codex'):
        p = tmp_path / name
        # ログの場所は PATH 経由では渡らないので、スクリプトに直接書く
        p.write_text(FAKE_CLI.replace('$EXPERT_LOG_DIR', str(logs)).replace('{name}', name))
        p.chmod(p.stat().st_mode | stat.S_IEXEC)
        paths[name] = str(p)
    monkeypatch.setenv('DATABASE_URL_SECRET_CHECK', 'must-not-pass')
    return paths, logs


@pytest.fixture
def central(monkeypatch):
    import requests
    calls = []
    state = {'status': 200}

    def fake_get(url, params=None, auth=None, timeout=None):
        calls.append({'url': url, 'params': params, 'auth': auth})
        if state['status'] != 200:
            return FakeResp(state['status'], {'error': 'x'})
        return FakeResp(200, {'token': TOK_C if url.endswith('/claude_code') else TOK_X, 'scope': 'tenant'})

    monkeypatch.setattr(requests, 'get', fake_get)
    return calls, state


def expert_app(tmp_path, clis, **over):
    paths, _ = clis
    cfg = dict(OIDC_ISSUER='https://central.example', OIDC_CLIENT_ID='app-1', OIDC_CLIENT_SECRET='csecret',
               CLAUDE_BIN=paths['claude'], CODEX_BIN=paths['codex'], EXPERT_PER_HOUR=3)
    cfg.update(over)
    app = make_app(tmp_path, **cfg)
    app.config['DEV_LOGIN'] = True
    return app


def start(c):
    return c.post('/api/live/start', headers=H).json['conversation_id']


@pytest.fixture(autouse=True)
def fake_gemini(monkeypatch):
    monkeypatch.setattr(live, 'create_ephemeral_token',
                        lambda cfg, user: ('auth_tokens/abc', __import__('datetime').datetime(2030, 1, 1)))


def test_off_by_default_no_tool(tmp_path, clis, central):
    app = expert_app(tmp_path, clis)
    c = login_as(app, 'tenant_admin')
    j = c.post('/api/live/start', headers=H).json
    names = [f['name'] for f in j['setup']['tools'][0]['functionDeclarations']]
    assert names == ['set_expression'] and 'ask_expert' not in j['setup']['systemInstruction']['parts'][0]['text']
    r = c.post(f"/api/conversations/{j['conversation_id']}/expert", headers=H, json={'question': 'q'})
    assert r.json == {'error': '専門家 AI は使わない設定です'} and central[0] == []


def test_claude_code_answers(tmp_path, clis, central):
    app = expert_app(tmp_path, clis, EXPERT_AI='claude', EXPERT_MODEL='sonnet')
    c = login_as(app, 'tenant_admin')
    j = c.post('/api/live/start', headers=H).json
    decl = j['setup']['tools'][0]['functionDeclarations']
    assert [f['name'] for f in decl] == ['set_expression', 'ask_expert']
    assert 'ask_expert' in j['setup']['systemInstruction']['parts'][0]['text']
    assert 'data-expert-name="Claude Code"' in c.get('/').get_data(as_text=True)

    r = c.post(f"/api/conversations/{j['conversation_id']}/expert", headers=H,
               json={'question': '役員報酬の決め方は？'})
    assert r.json == {'answer': 'ぼくの答え（Claude）', 'expert': 'Claude Code'}
    call = central[0][-1]
    assert call['url'] == 'https://central.example/oidc/claude_code'
    assert call['auth'] == ('app-1', 'csecret')
    assert call['params'] == {'tenant_id': '1'}     # sub が admin:12 の形でなければ付けない

    log = (clis[1] / 'claude.log').read_text()
    assert 'CLAUDE_CODE_OAUTH_TOKEN=' + TOK_C in log
    assert '-p' in log and '--tools' in log and '--strict-mcp-config' in log and '--model sonnet' in log
    assert '役員報酬の決め方は？' in log.split('STDIN:')[1]
    # このアプリの秘密は CLI に渡さない
    assert 'must-not-pass' not in log and 'test-key' not in log and 'csecret' not in log
    assert 'PWD:' + str(tmp_path) not in log and '/concierge-expert-' in log
    rows = app.extensions['concierge_db'].list_expert_questions(j['conversation_id'])
    assert rows[0]['expert'] == 'claude' and rows[0]['answer'] == 'ぼくの答え（Claude）'
    assert TOK_C not in json.dumps(rows, default=str)
    hist = c.get('/history').get_data(as_text=True)
    assert '役員報酬の決め方は？' in hist and 'ぼくの答え（Claude）' in hist


def test_codex_answers_from_output_file(tmp_path, clis, central):
    app = expert_app(tmp_path, clis)
    c = login_as(app, 'system_admin')
    c.post('/settings', data={'csrf': csrf_of(c), 'EXPERT_AI': 'codex'})
    cid = start(c)
    r = c.post(f'/api/conversations/{cid}/expert', headers=H, json={'question': '減価償却とは'})
    assert r.json['answer'] == 'ぼくの答え（Codex）' and r.json['expert'] == 'Codex'
    assert central[0][-1]['url'] == 'https://central.example/oidc/codex'
    log = (clis[1] / 'codex.log').read_text()
    assert 'CODEX_ACCESS_TOKEN=' + TOK_X in log and 'CODEX_HOME=' in log
    for flag in ('exec', '--sandbox read-only', '--ephemeral', '--ignore-user-config', '--skip-git-repo-check'):
        assert flag in log
    stdin = log.split('STDIN:')[1]
    assert '減価償却とは' in stdin and '税理士の先生' in stdin     # Codex は指示も質問と一緒に渡す


def test_openai_session_gets_ask_expert(tmp_path, clis, central, monkeypatch):
    import requests
    sent = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        sent.update(json)
        return FakeResp(200, {'value': 'ek_1', 'expires_at': 1900000000})

    monkeypatch.setattr(requests, 'post', fake_post)
    app = expert_app(tmp_path, clis, AI_PROVIDER='openai', OPENAI_API_KEY='sk-x', EXPERT_AI='codex')
    c = login_as(app, 'tenant_admin')
    assert c.post('/api/live/start', headers=H).status_code == 200
    tools = {t['name']: t for t in sent['session']['tools']}
    assert tools['ask_expert']['parameters']['properties']['question']['type'] == 'string'


def test_errors_are_told_not_leaked(tmp_path, clis, central, caplog):
    calls, state = central
    app = expert_app(tmp_path, clis, EXPERT_AI='claude')
    c = login_as(app, 'tenant_admin')
    cid = start(c)
    url = f'/api/conversations/{cid}/expert'
    state['status'] = 404
    assert 'マイページ' in c.post(url, headers=H, json={'question': 'a'}).json['error']
    state['status'] = 403
    assert '許可されていません' in c.post(url, headers=H, json={'question': 'a'}).json['error']
    # 1 時間に 3 回まで
    state['status'] = 200
    assert c.post(url, headers=H, json={'question': 'a'}).json['answer']
    assert 'しばらく' in c.post(url, headers=H, json={'question': 'a'}).json['error']
    # ほかの人の会話には聞けない
    other = login_as(app, 'app_manager')
    assert other.post(url, headers=H, json={'question': 'a'}).status_code == 404
    assert c.post(url, json={'question': 'a'}).status_code == 403   # 画面以外から


def test_cli_failure_hides_token(tmp_path, clis, central, caplog):
    paths, _ = clis
    bad = tmp_path / 'bad'
    bad.write_text('#!/bin/sh\necho "auth failed for $CLAUDE_CODE_OAUTH_TOKEN" >&2\nexit 1\n')
    bad.chmod(0o755)
    app = expert_app(tmp_path, clis, EXPERT_AI='claude', CLAUDE_BIN=str(bad))
    c = login_as(app, 'tenant_admin')
    r = c.post(f'/api/conversations/{start(c)}/expert', headers=H, json={'question': 'a'})
    assert 'つながりませんでした' in r.json['error']
    assert TOK_C not in caplog.text and 'auth failed for ***' in caplog.text


def test_timeout(tmp_path, clis, central):
    slow = tmp_path / 'slow'
    slow.write_text('#!/bin/sh\nsleep 5\n')
    slow.chmod(0o755)
    cfg = {'EXPERT_AI': 'claude', 'CLAUDE_BIN': str(slow), 'EXPERT_TIMEOUT': 1, 'OFFICE_NAME': 'x',
           'OIDC_ISSUER': 'https://c', 'OIDC_CLIENT_ID': 'a', 'OIDC_CLIENT_SECRET': 'b'}
    with pytest.raises(expert.ExpertError):
        expert.run_cli('claude', TOK_C, 'q', cfg)


def test_settings_expert_choice(tmp_path, clis, central):
    app = expert_app(tmp_path, clis)
    c = login_as(app, 'system_admin')
    html = c.get('/settings').get_data(as_text=True)
    assert 'name="EXPERT_AI"' in html and 'Codex' in html
    html = c.post('/settings', data={'csrf': csrf_of(c), 'EXPERT_AI': 'gpt'}).get_data(as_text=True)
    assert '専門家 AI を一覧から' in html
    html = c.post('/settings', data={'csrf': csrf_of(c), 'EXPERT_TIMEOUT': '999'}).get_data(as_text=True)
    assert '20〜150' in html
