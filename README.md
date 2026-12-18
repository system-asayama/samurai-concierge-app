# samurai-concierge-app（AIコンシェルジュ）

顧問先の経営者が **声で話しかけられる AI アシスタント**。Gemini Live でリアルタイムに会話し、
キャラクターが 12 の表情で反応する。ログインはセントラルログイン（central-login-system の OIDC）。

## 第1段階でできること

- 声での会話（話している途中で割り込める）。文字でも送れる
- キャラクターの 12 表情：待機・聞いている・考え中・話している（口パク）＋ AI が選ぶ 8 つの気持ち
  （ふつう・うれしい・笑う・驚き・困る・ごめんなさい・説明・応援）
- 会話の文字起こしを DB に保存（「記録」画面で見られる。第3段階の点検・税理士の確認で使う）
- 会社の数字・申告書・やり取りの履歴は **まだ見ない**（第2段階）。AI には「推測で数字を作らない」
  「税金の判断は断定せず税理士へ」と指示してある（`concierge/live.py`）

## 仕組み

```
ブラウザ ──① /api/live/start ──▶ このアプリ ──② 一時トークンを作る ──▶ Gemini API
   │                                    （API キーはサーバーだけが持つ）
   └──③ WebSocket（一時トークン）で音声をやり取り ──▶ Gemini Live
   └──④ 文字起こしを /api/conversations/<id>/messages に保存
```

- 一時トークンは 1 回だけ・数分で期限切れ。モデル・人格（システム指示）・声・関数を固定して埋め込むので、
  ブラウザから指示を書き換えられない
- 表情は AI が `set_expression` 関数で選ぶ。聞いている・話しているなどは画面が音から自動で切り替える

## 設定（サーバーの `~/apps/samurai-concierge-app/.env`）

| 変数 | 内容 |
|---|---|
| `OIDC_ISSUER` | セントラルログインの URL（例 `https://login.example.com`） |
| `OIDC_CLIENT_ID` / `OIDC_CLIENT_SECRET` | セントラルの「連携アプリ」に登録して表示された値 |
| `GEMINI_API_KEY` | Google AI Studio の API キー |
| `SECRET_KEY` | 任意。無ければクライアントシークレットから作る |
| `GEMINI_LIVE_MODEL` | 任意。既定 `gemini-3.1-flash-live-preview` |
| `GEMINI_VOICE` | 任意。既定 `Puck`（Charon / Kore / Fenrir / Aoede など） |
| `CHARACTER_NAME` / `OFFICE_NAME` | 任意。キャラクター名（既定「サムライくん」）・事務所名 |
| `LIVE_SESSION_MINUTES` / `LIVE_SESSIONS_PER_HOUR` | 任意。1 回の会話の上限（既定 15 分）・1 人 1 時間の回数（既定 20） |

### セントラルログインへの登録

システム管理者でセントラルにログイン → マイページ →「連携アプリ（セントラルログイン）」→「連携アプリを登録」

- 利用できる人：`AIコンシェルジュ`（`concierge`）
- ログイン時に選んでもらうもの：**法人**（どの会社として話すかを AI に伝えるため）
- ログイン後に戻す URL：`https://<このアプリのドメイン>/auth/callback`
- ログアウトを知らせる URL：`https://<このアプリのドメイン>/auth/backchannel-logout`
- ログアウト後に戻す URL：`https://<このアプリのドメイン>/`

マイクを使うので **HTTPS 必須**（localhost を除く）。

### キャラクター

組み込みのキャラクターは、サムライがモチーフの「サムライくん」（ちょんまげ・桜の家紋の羽織・刀・扇子）。

![12 の表情](docs/character-expressions.png)

### キャラクターの絵を差し替える

`concierge/static/character/<表情>.png`（webp・jpg・svg も可）に置く
（`idle` `listening` `thinking` `speaking` `neutral` `happy` `laugh` `surprised` `worried` `apologize` `explain` `cheer`）。
置いた表情だけ絵になり、無い表情は組み込みの SVG で描く。

## 手元で動かす

```bash
pip install -r requirements-dev.txt
DEV_LOGIN=1 GEMINI_API_KEY=... python app.py     # セントラルを通さず仮の利用者でログイン
pytest -q
```

## 次の段階

- 第2段階：freee の月次の数字・事務所運営アプリのやり取り・申告書を読み込み、数字を画面に出しながら説明
- 第3段階：会話を別の AI が点検し、担当税理士が確認する画面。全顧問先へ展開
- 声を ElevenLabs に替える（Gemini は文字で返し、ElevenLabs で読み上げる）
