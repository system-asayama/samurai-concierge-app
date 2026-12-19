/* Gemini Live との音声会話
 * 1. サーバーの /api/live/start で一時トークンと設定をもらう（API キーはブラウザに来ない）
 * 2. Gemini Live に WebSocket でつなぎ、マイクの音声を送り、返ってきた声を再生する
 * 3. 文字起こしを 1 発言ずつサーバーに保存する
 */
(function () {
  'use strict';

  var WS_URL = 'wss://generativelanguage.googleapis.com/ws/' +
    'google.ai.generativelanguage.v1alpha.GenerativeService.BidiGenerateContentConstrained';
  var STATIC = document.currentScript.src.replace(/live\.js(\?.*)?$/, '');

  var $ = function (id) { return document.getElementById(id); };
  var app = $('app');
  var NAME = app.getAttribute('data-character-name');
  var character, ws, conv = null, micCtx, micStream, micNode, playCtx, playNode;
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
    who.textContent = role === 'user' ? 'あなた' : NAME;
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

  function onServerMessage(msg) {
    if (msg.setupComplete) {
      connected = true;
      setButtons();
      status('つながりました。どうぞ、話しかけてください');
      setExpr('happy');
      // 最初のあいさつをしてもらう（記録には残さない）
      send({ realtimeInput: { text: '（会話が始まりました。相手の名前を呼んで、短くあいさつしてください）' } });
      return;
    }
    if (msg.toolCall && msg.toolCall.functionCalls) {
      var responses = msg.toolCall.functionCalls.map(function (fc) {
        if (fc.name === 'set_expression' && fc.args && fc.args.expression) {
          character.base = fc.args.expression;
          setExpr(speaking ? 'speaking' : fc.args.expression);
          if (speaking) character.render();
        }
        return { id: fc.id, name: fc.name, response: { result: 'ok' } };
      });
      send({ toolResponse: { functionResponses: responses } });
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
    if (sc.interrupted) {
      // 話しかけられたので、再生中の声を捨てて聞く
      if (playNode) playNode.port.postMessage('clear');
      flushBot();
      setSpeaking(false);
      setExpr('listening');
    }
    if (sc.modelTurn && sc.modelTurn.parts) {
      flushUser();
      sc.modelTurn.parts.forEach(function (p) {
        if (p.inlineData && p.inlineData.data && /audio/.test(p.inlineData.mimeType || 'audio')) {
          playNode.port.postMessage(bufferFromB64(p.inlineData.data));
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
  }

  function setupAudio() {
    // どちらもクリックの中で作る（ブラウザの自動再生の制限のため）
    playCtx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 24000 });
    micCtx = new (window.AudioContext || window.webkitAudioContext)();
    return Promise.all([
      playCtx.audioWorklet.addModule(STATIC + 'player-worklet.js'),
      micCtx.audioWorklet.addModule(STATIC + 'capture-worklet.js'),
      navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      }),
    ]).then(function (r) {
      micStream = r[2];
      playNode = new AudioWorkletNode(playCtx, 'player-processor');
      playNode.connect(playCtx.destination);
      playNode.port.onmessage = function (e) {
        if (e.data.playing !== undefined) setSpeaking(e.data.playing);
        if (e.data.level !== undefined && speaking) character.mouth(Math.min(1, e.data.level * 6));
      };
      var src = micCtx.createMediaStreamSource(micStream);
      micNode = new AudioWorkletNode(micCtx, 'capture-processor');
      micNode.port.onmessage = function (e) {
        if (!connected || muted) return;
        send({ realtimeInput: { audio: { data: b64FromBuffer(e.data.pcm), mimeType: 'audio/pcm;rate=16000' } } });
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
    var audioReady = setupAudio();
    Promise.all([api('/api/live/start'), audioReady]).then(function (r) {
      conv = r[0];
      ws = new WebSocket(WS_URL + '?access_token=' + encodeURIComponent(conv.token));
      ws.onopen = function () { send({ setup: conv.setup }); };
      ws.onmessage = function (ev) {
        var p = typeof ev.data === 'string' ? Promise.resolve(ev.data) : ev.data.text();
        p.then(function (t) {
          var m; try { m = JSON.parse(t); } catch (e) { return; }
          onServerMessage(m);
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
    if (app.getAttribute('data-gemini-ready') !== '1') {
      status(app.getAttribute('data-is-admin') === '1'
        ? 'Gemini の API キーがまだです。右上の「設定」から入れてください'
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
      send({ realtimeInput: { text: t } });
    });
    window.addEventListener('beforeunload', function () { if (connected) stop(true); });
  });
})();
