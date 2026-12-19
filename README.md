# samurai-concierge-app（AIコンシェルジュ）

顧問先の経営者が **声で話しかけられる AI アシスタント**。Gemini Live か OpenAI Realtime（設定画面で選ぶ）でリアルタイムに会話し、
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
- OpenAI のときは ② で OpenAI の一時キー（client secret。2 分で期限切れ）を作り、③ は OpenAI Realtime の
  WebSocket（24kHz の音声）になる。OpenAI は会話中に設定を変えられる仕組みなので、Gemini ほど固くは
  人格・声を固定できない（変えられるのは、その一時キーで始めた 1 回の会話の中だけ）
- 表情は AI が `set_expression` 関数で選ぶ。聞いている・話しているなどは画面が音から自動で切り替える

## 設定

### アプリの「設定」画面（システム管理者・アプリ管理者）

使う AI（Gemini Live / OpenAI Realtime）・それぞれの API キー・モデル・声・キャラクター名・事務所名・
会話の上限は、アプリにログインして右上の「設定」（`/settings`）で変えられる。サーバーの作業は要らない。
両方の API キーを入れておけば、「会話に使う AI」を切り替えるだけでどちらでも話せる（次の会話から反映）。

- 保存した値は DB（`concierge_settings`）に入り、下の環境変数より優先する。空にすると環境変数の値に戻る
- API キーは `SECRET_KEY` から作った鍵で暗号化して保存し、画面には末尾 4 文字しか出さない。
  `SECRET_KEY` を変えると読めなくなるので、そのときは画面で入れ直す
- 設定画面を開けるのは、セントラルの role が `system_admin`・`app_manager` の人だけ

### サーバーの `~/apps/samurai-concierge-app/.env`

| 変数 | 内容 |
|---|---|
| `OIDC_ISSUER` | セントラルログインの URL（例 `https://login.example.com`） |
| `OIDC_CLIENT_ID` / `OIDC_CLIENT_SECRET` | セントラルの「連携アプリ」に登録して表示された値 |
| `GEMINI_API_KEY` | 任意。Google AI Studio の API キー（ふつうは設定画面で入れる） |
| `SECRET_KEY` | 任意。無ければクライアントシークレットから作る（設定画面の API キーの暗号化にも使う） |
| `AI_PROVIDER` | 任意。`gemini`（既定）か `openai` |
| `OPENAI_API_KEY` | 任意。OpenAI の API キー（ふつうは設定画面で入れる） |
| `OPENAI_REALTIME_MODEL` / `OPENAI_VOICE` | 任意。既定 `gpt-realtime-2.1` / `marin` |
| `OPENAI_TRANSCRIBE_MODEL` | 任意。相手の声の文字起こし。既定 `gpt-transcribe` |
| `GEMINI_LIVE_MODEL` | 任意。既定 `gemini-3.1-flash-live-preview` |
| `GEMINI_VOICE` | 任意。既定 `Puck`（Charon / Kore / Fenrir / Aoede など） |
| `CHARACTER_NAME` / `OFFICE_NAME` | 任意。キャラクター名（既定「サムライくん」）・事務所名 |
| `LIVE_SESSION_MINUTES` / `LIVE_SESSIONS_PER_HOUR` | 任意。1 回の会話の上限（既定 15 分）・1 人 1 時間の回数（既定 20） |
| `EXPERT_AI` | 任意。専門家 AI。`off`（既定）/ `claude`（Claude Code）/ `codex`（Codex）。ふつうは設定画面で選ぶ |
| `EXPERT_MODEL` / `EXPERT_TIMEOUT` / `EXPERT_PER_HOUR` | 任意。専門家 AI のモデル（空なら CLI の既定）・待つ秒数（既定 90）・1 人 1 時間の回数（既定 10） |

### 専門家 AI（Claude Code / Codex）

音声の AI（Gemini / OpenAI）が自信を持って答えられない込み入った質問は、`ask_expert` という関数で
サーバーに回し、Claude Code か Codex の CLI に答えさせる（1 分ほどかかる）。答えは音声の AI が要約して声で伝える。

- トークンは、セントラルログインのマイページ「AI 連携（Claude Code・Codex）」で登録した定額プランのもの。
  質問のたびに `/oidc/claude_code` か `/oidc/codex` で受け取る（本人用 → 店舗用 → 法人用 → 事務所の法人用 の順）。
  このアプリには保存しない
- セントラルの連携アプリの設定で、このアプリに「Claude Code・Codex の利用を許可する」を付ける
- CLI は空の一時フォルダで、道具（ファイル操作・コマンド・MCP）を使わせずに 1 回だけ動かす。
  渡す環境変数はトークンと PATH などだけ（このアプリの API キー・DB の URL は渡さない）
- 質問と答えは `concierge_expert_questions` に残り、「会話の記録」で見られる
- CLI は Docker イメージに入れている（`Dockerfile` の `CLAUDE_CODE_VERSION` / `CODEX_VERSION`）

### セントラルログインへの登録

システム管理者でセントラルにログイン → マイページ →「連携アプリ（セントラルログイン）」→「連携アプリを登録」

- 利用できる人：`AIコンシェルジュ`（`concierge`）
- ログイン時に選んでもらうもの：**法人**（どの会社として話すかを AI に伝えるため）
- ログイン後に戻す URL：`https://<このアプリのドメイン>/auth/callback`
- ログアウトを知らせる URL：`https://<このアプリのドメイン>/auth/backchannel-logout`
- ログアウト後に戻す URL：`https://<このアプリのドメイン>/`

マイクを使うので **HTTPS 必須**（localhost を除く）。

### キャラクター

キャラクターは、兜・紋付のジャケット・白い手袋のサムライ「サムライくん」。
絵は `concierge/static/character/base.webp`（背景を透明にしたもの）1 枚で、12 の表情はこの絵に
目・口（口パク）・効果（桜・汗・！など）を重ね、体の傾き・跳ねる動きを付けて作っている。

![12 の表情](docs/character-expressions.png)

### 表情ごとの絵に差し替える

表情ごとに描いた絵がある場合は `concierge/static/character/<表情>.png`（webp・jpg・svg も可）に置く
（`idle` `listening` `thinking` `speaking` `neutral` `happy` `laugh` `surprised` `worried` `apologize` `explain` `cheer`）。
置いた表情だけその絵になり、無い表情は base の絵に重ねて作る。base も無ければ組み込みの SVG で描く。
base の絵を替えたときは、`concierge/static/js/character.js` の `P`（目・口の位置と肌の色）も合わせる。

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
