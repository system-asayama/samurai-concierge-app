/* 音声 AI（Gemini Live / OpenAI Realtime）との音声会話
 * 1. サーバーの /api/live/start で一時トークンと設定をもらう（API キーはブラウザに来ない）
 * 2. 設定画面で選んだ AI に WebSocket でつなぎ、マイクの音声を送り、返ってきた声を再生する
 * 3. 文字起こしを 1 発言ずつサーバーに保存する
 * AI ごとの違い（つなぎ方・送るもの・届くもの）は下の PROVIDERS にまとめる
 */
(function () {
  'use strict';

  var WS_URL = 'wss://generativelanguage.googleapis.com/ws/' +
    'google.ai.generativelanguage.v1alpha.GenerativeService.BidiGenerateContentConstrained';
  var STATIC = document.currentScript.src.replace(/live\.js(\?.*)?$/, '');

  var $ = function (id) { return document.getElementById(id); };
  var app = $('app');
  var NAME = app.getAttribute('data-character-name');
  var GREETING = '（会話が始まりました。相手の名前を呼んで、短くあいさつしてください）';
  var character, ws, conv = null, provider = null, micCtx, micStream, micNode, playCtx, playNode;
  var connected = false, muted = false, speaking = false, speakOffTimer = null, endTimer = null;
  var userBuf = '', botBuf = '', userLogged = false, saveChain = Promise.resolve();
  var lastVoiceAt = 0;

  function api(path, body) {
    return fetch(path, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'concierge' },
      body: JSON.stringify(body || {}),
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) throw new Error(j.error || ('エラー（' + r.status + '）'));
        return j;
      });
    });
  }

  function status(t) { $('status').textContent = t; }
  function caption(t) { $('caption').textContent = t; }
  function setExpr(e) { if (character) character.set(e); }

  function addLog(role, text) {
    var p = document.createElement('p');
    p.className = 'msg ' + role;
    var who = document.createElement('span');
    who.className = 'who';
    who.textContent = role === 'user' ? 'あなた' : (role === 'expert' ? '専門家 AI' : NAME);
    p.appendChild(who);
    p.appendChild(document.createTextNode(text));
    $('log').appendChild(p);
    $('log').scrollTop = $('log').scrollHeight;
  }

  function save(role, text) {
    text = (text || '').trim();
    if (!text || !conv) return;
    addLog(role, text);
    var id = conv.conversation_id;
    saveChain = saveChain.then(function () {
      return api('/api/conversations/' + id + '/messages', { role: role, text: text });
    }).catch(function () { /* 記録に失敗しても会話は続ける */ });
  }

  function flushUser() {
    if (!userLogged && userBuf.trim()) { save('user', userBuf); }
    userLogged = true;
    userBuf = '';
  }
  function flushBot() {
    if (botBuf.trim()) save('assistant', botBuf);
    botBuf = '';
  }

  function b64FromBuffer(buf) {
    var bytes = new Uint8Array(buf), s = '';
    for (var i = 0; i < bytes.length; i += 0x8000) {
      s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    }
    return btoa(s);
  }
  function bufferFromB64(b64) {
    var s = atob(b64), bytes = new Uint8Array(s.length);
    for (var i = 0; i < s.length; i++) bytes[i] = s.charCodeAt(i);
    return bytes.buffer;
  }

  function send(obj) {
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(obj));
  }

  function setSpeaking(on) {
    if (on) {
      clearTimeout(speakOffTimer);
      if (!speaking) { speaking = true; setExpr('speaking'); status(NAME + 'が話しています（話しかけると止まります）'); }
    } else if (speaking) {
      clearTimeout(speakOffTimer);
      speakOffTimer = setTimeout(function () {
        speaking = false;
        if (character) character.mouth(0);
        if (connected) { setExpr(character.base || 'idle'); status('どうぞ、話しかけてください'); }
      }, 450);
    }
  }

  // ---- AI に関係なく使う動き ----------------------------------------------
  function onConnected() {
    connected = true;
    setButtons();
    status('つながりました。どうぞ、話しかけてください');
    setExpr('happy');
    provider.greet();       // 最初のあいさつをしてもらう（記録には残さない）
  }
  function applyExpression(expr) {
    if (!expr) return;
    character.base = expr;
    setExpr(speaking ? 'speaking' : expr);
    if (speaking) character.render();
  }
  function onInterrupted() {
    // 話しかけられたので、再生中の声を捨てて聞く
    if (playNode) playNode.port.postMessage('clear');
    flushBot();
    setSpeaking(false);
    setExpr('listening');
  }
  function playAudio(b64) { if (playNode) playNode.port.postMessage(bufferFromB64(b64)); }

  // 込み入った質問を、サーバー経由で専門家 AI（Claude Code / Codex）に聞く。
  // 結果は {answer} か {error}。どちらも音声の AI に返し、AI が声で伝える
  var expertPending = 0;
  function askExpert(args) {
    var question = ((args && args.question) || '').trim();
    var c = conv;
    if (!c) return Promise.resolve({ error: '会話が終わっています' });
    expertPending++;
    var who = app.getAttribute('data-expert-name') || '専門家 AI';
    status(who + 'に聞いています…（1 分ほどかかります）');
    setExpr('thinking');
    if (question) addLog('expert', '🔎 ' + who + 'に質問：' + question);
    return api('/api/conversations/' + c.conversation_id + '/expert', { question: question })
      .catch(function (err) { return { error: err.message || String(err) }; })
      .then(function (r) {
        expertPending--;
        if (conv === c && connected && !speaking) status('どうぞ、話しかけてください');
        return r.error ? { error: r.error } : { answer: r.answer };
      });
  }

  // ---- Gemini Live ---------------------------------------------------------
  var gemini = {
    micRate: 16000,
    open: function (c) { return new WebSocket(WS_URL + '?access_token=' + encodeURIComponent(c.token)); },
    onOpen: function (c) { send({ setup: c.setup }); },
    sendAudio: function (b64) { send({ realtimeInput: { audio: { data: b64, mimeType: 'audio/pcm;rate=16000' } } }); },
    sendText: function (t) { send({ realtimeInput: { text: t } }); },
    greet: function () { send({ realtimeInput: { text: GREETING } }); },
    onMessage: function (msg) {
      if (msg.setupComplete) { onConnected(); return; }
      if (msg.toolCall && msg.toolCall.functionCalls) {
        var c = conv;
        Promise.all(msg.toolCall.functionCalls.map(function (fc) {
          if (fc.name === 'ask_expert') {
            return askExpert(fc.args).then(function (r) { return { id: fc.id, name: fc.name, response: r }; });
          }
          if (fc.name === 'set_expression' && fc.args) applyExpression(fc.args.expression);
          return { id: fc.id, name: fc.name, response: { result: 'ok' } };
        })).then(function (responses) {
          if (conv === c) send({ toolResponse: { functionResponses: responses } });
        });
        return;
      }
      if (msg.goAway) {
        status('まもなく接続が切れます。続きは「話す」を押し直してください');
      }
      var sc = msg.serverContent;
      if (!sc) return;
      if (sc.inputTranscription && sc.inputTranscription.text) {
        if (userLogged) { userLogged = false; }
        userBuf += sc.inputTranscription.text;
        caption(userBuf);
        if (!speaking) setExpr('thinking');
      }
      if (sc.interrupted) onInterrupted();
      if (sc.modelTurn && sc.modelTurn.parts) {
        flushUser();
        sc.modelTurn.parts.forEach(function (p) {
          if (p.inlineData && p.inlineData.data && /audio/.test(p.inlineData.mimeType || 'audio')) {
            playAudio(p.inlineData.data);
          }
        });
      }
      if (sc.outputTranscription && sc.outputTranscription.text) {
        flushUser();
        botBuf += sc.outputTranscription.text;
        caption(botBuf);
      }
      if (sc.turnComplete) {
        flushUser();
        flushBot();
        userLogged = false;
      }
    },
  };

  // ---- OpenAI Realtime -----------------------------------------------------
  // 音声は 24kHz・16bit PCM の base64。相手の発話の区切りはサーバーが判断する（server_vad）
  var openaiResponding = false, openaiWantResponse = false;
  function openaiRespond() {
    // 返事の途中に頼むとエラーになるので、終わってから頼む
    if (openaiResponding) openaiWantResponse = true; else send({ type: 'response.create' });
  }
  var openai = {
    micRate: 24000,
    open: function (c) {
      // ブラウザの WebSocket はヘッダーを付けられないので、一時キーはサブプロトコルで渡す
      return new WebSocket(c.url, ['realtime', 'openai-insecure-api-key.' + c.token]);
    },
    onOpen: function () { openaiResponding = false; openaiWantResponse = false; },
    sendAudio: function (b64) { send({ type: 'input_audio_buffer.append', audio: b64 }); },
    sendText: function (t) {
      if (openaiResponding) send({ type: 'response.cancel' });
      send({ type: 'conversation.item.create',
             item: { type: 'message', role: 'user', content: [{ type: 'input_text', text: t }] } });
      send({ type: 'response.create' });
    },
    greet: function () {
      send({ type: 'conversation.item.create',
             item: { type: 'message', role: 'system', content: [{ type: 'input_text', text: GREETING }] } });
      send({ type: 'response.create' });
    },
    onMessage: function (msg) {
      switch (msg.type) {
        case 'session.created':
          onConnected();
          break;
        case 'input_audio_buffer.speech_started':
          onInterrupted();
          break;
        case 'conversation.item.input_audio_transcription.delta':
          userBuf += msg.delta || '';
          caption(userBuf);
          if (!speaking) setExpr('thinking');
          break;
        case 'conversation.item.input_audio_transcription.completed':
          // 相手の発言は、文字起こしが終わった時点で 1 つにまとめて保存する
          userBuf = '';
          save('user', msg.transcript || '');
          break;
        case 'response.created':
          openaiResponding = true;
          break;
        case 'response.output_audio.delta':
          playAudio(msg.delta);
          break;
        case 'response.output_audio_transcript.delta':
          botBuf += msg.delta || '';
          caption(botBuf);
          break;
        case 'response.function_call_arguments.done':
          if (msg.name === 'ask_expert') {
            var args = {}, c = conv;
            try { args = JSON.parse(msg.arguments || '{}'); } catch (e) { /* 形が違うものは空の質問 */ }
            askExpert(args).then(function (r) {
              if (conv !== c) return;
              send({ type: 'conversation.item.create',
                     item: { type: 'function_call_output', call_id: msg.call_id, output: JSON.stringify(r) } });
              openaiRespond();
            });
            break;
          }
          if (msg.name === 'set_expression') {
            try { applyExpression(JSON.parse(msg.arguments || '{}').expression); } catch (e) { /* 形が違うものは無視 */ }
          }
          send({ type: 'conversation.item.create',
                 item: { type: 'function_call_output', call_id: msg.call_id, output: '{"result":"ok"}' } });
          break;
        case 'response.done':
          openaiResponding = false;
          flushBot();
          // 表情を変えただけで返事（声）が無かったときは、続けて話してもらう
          var out = (msg.response && msg.response.output) || [];
          var called = out.some(function (o) { return o.type === 'function_call'; });
          var spoke = out.some(function (o) { return o.type === 'message'; });
          if (openaiWantResponse) {
            openaiWantResponse = false;
            send({ type: 'response.create' });
          } else if (called && !spoke && !expertPending && msg.response.status === 'completed') {
            send({ type: 'response.create' });
          }
          break;
        case 'error':
          // 返事が無いときの取り消しなど、会話に影響しないエラーもここに来る
          if (window.console) console.warn('OpenAI Realtime:', msg.error && msg.error.message);
          if (!connected && msg.error) status('AI に接続できませんでした（' + (msg.error.message || '') + '）');
          break;
      }
    },
  };

  var PROVIDERS = { gemini: gemini, openai: openai };

  function setupAudio(stream) {
    micStream = stream;
    return Promise.all([
      playCtx.audioWorklet.addModule(STATIC + 'player-worklet.js'),
      micCtx.audioWorklet.addModule(STATIC + 'capture-worklet.js'),
    ]).then(function () {
      playNode = new AudioWorkletNode(playCtx, 'player-processor');
      playNode.connect(playCtx.destination);
      playNode.port.onmessage = function (e) {
        if (e.data.playing !== undefined) setSpeaking(e.data.playing);
        if (e.data.level !== undefined && speaking) character.mouth(Math.min(1, e.data.level * 6));
      };
      var src = micCtx.createMediaStreamSource(micStream);
      micNode = new AudioWorkletNode(micCtx, 'capture-processor',
        { processorOptions: { targetRate: provider.micRate } });
      micNode.port.onmessage = function (e) {
        if (!connected || muted) return;
        provider.sendAudio(b64FromBuffer(e.data.pcm));
        if (e.data.rms > 0.04) {
          lastVoiceAt = Date.now();
          if (!speaking && character.expr !== 'thinking') setExpr('listening');
        } else if (!speaking && character.expr === 'listening' && Date.now() - lastVoiceAt > 1500) {
          setExpr('idle');
        }
      };
      src.connect(micNode);
    });
  }

  function start() {
    $('talk').disabled = true;
    status('準備しています…');
    setExpr('thinking');
    // マイクの許可はクリックの中で求める（音声の形は AI によって違うので、つなぎ先が決まってから作る）
    var mic = navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    }).then(function (stream) { micStream = stream; return stream; });
    // 再生とマイクの準備もクリックの中で作る（ブラウザの自動再生の制限のため）
    playCtx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 24000 });
    micCtx = new (window.AudioContext || window.webkitAudioContext)();
    Promise.all([api('/api/live/start'), mic]).then(function (r) {
      conv = r[0];
      provider = PROVIDERS[conv.provider] || gemini;
      return setupAudio(r[1]);
    }).then(function () {
      ws = provider.open(conv);
      ws.onopen = function () { provider.onOpen(conv); };
      ws.onmessage = function (ev) {
        var p = typeof ev.data === 'string' ? Promise.resolve(ev.data) : ev.data.text();
        p.then(function (t) {
          var m; try { m = JSON.parse(t); } catch (e) { return; }
          provider.onMessage(m);
        });
      };
      ws.onerror = function () { status('接続でエラーが起きました'); };
      ws.onclose = function (ev) {
        var was = connected;
        stop(true);
        if (!was && ev.code !== 1000) {
          status('AI に接続できませんでした' + (ev.reason ? '（' + ev.reason + '）' : ''));
          setExpr('apologize');
        }
      };
      endTimer = setTimeout(function () {
        status('長くなったので一度区切りました。続きは「話す」を押してください');
        stop();
      }, conv.max_minutes * 60 * 1000);
      $('talk').disabled = false;
      setButtons();
    }).catch(function (err) {
      stop(true);
      var msg = err && err.name === 'NotAllowedError' ? 'マイクの使用を許可してください' : (err.message || String(err));
      status(msg);
      setExpr('apologize');
    });
  }

  function stop(quiet) {
    var wasConnected = connected;
    connected = false;
    clearTimeout(endTimer);
    flushUser();
    flushBot();
    if (ws) { try { ws.close(1000); } catch (e) { /* もう閉じている */ } ws = null; }
    if (micStream) { micStream.getTracks().forEach(function (t) { t.stop(); }); micStream = null; }
    if (micCtx) { micCtx.close().catch(function () {}); micCtx = null; }
    if (playCtx) { playCtx.close().catch(function () {}); playCtx = null; }
    playNode = null; micNode = null;
    speaking = false;
    if (conv) {
      var id = conv.conversation_id;
      saveChain = saveChain.then(function () { return api('/api/conversations/' + id + '/end'); }).catch(function () {});
      conv = null;
    }
    $('talk').disabled = false;
    setButtons();
    if (wasConnected && !quiet) { status('会話を終えました'); }
    if (wasConnected) setExpr('idle');
  }

  function setButtons() {
    $('talk').textContent = (connected || conv) ? '終わる' : '話す';
    $('talk').classList.toggle('danger', !!(connected || conv));
    $('mute').disabled = !connected;
    $('text-input').disabled = !connected;
    $('text-send').disabled = !connected;
    $('mute').textContent = muted ? '🔇' : '🎙️';
  }

  document.addEventListener('DOMContentLoaded', function () {
    character = $('character')._character || new window.ConciergeCharacter($('character'));
    $('character')._character = character;
    if (app.getAttribute('data-ai-ready') !== '1') {
      status(app.getAttribute('data-is-admin') === '1'
        ? app.getAttribute('data-provider-name') + ' の API キーがまだです。右上の「設定」から入れてください'
        : 'AI の設定がまだです。管理者に連絡してください');
      $('talk').disabled = true;
    }
    if (!navigator.mediaDevices || !window.AudioWorkletNode) {
      status('このブラウザでは音声会話を使えません（最新の Chrome・Safari・Edge をお使いください）');
      $('talk').disabled = true;
    }
    $('talk').addEventListener('click', function () {
      if (connected || conv) stop(); else start();
    });
    $('mute').addEventListener('click', function () {
      muted = !muted;
      setButtons();
      status(muted ? 'マイクを止めています' : 'どうぞ、話しかけてください');
    });
    $('text-form').addEventListener('submit', function (e) {
      e.preventDefault();
      var t = $('text-input').value.trim();
      if (!t || !connected) return;
      $('text-input').value = '';
      flushUser();
      save('user', t);
      userLogged = true;
      if (playNode) playNode.port.postMessage('clear');
      setExpr('thinking');
      provider.sendText(t);
    });
    window.addEventListener('beforeunload', function () { if (connected) stop(true); });
  });
})();
