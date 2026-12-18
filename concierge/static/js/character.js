/* キャラクター（12 の表情）。
 * 絵（PNG など）を static/character/<表情>.png に置くとそちらを使い、無い表情は下の SVG で描く。
 * 表情: idle listening thinking speaking / neutral happy laugh surprised worried apologize explain cheer
 */
(function () {
  'use strict';

  // サムライ：ちょんまげ（月代）・紋付の羽織・刀・扇子
  var SKIN = '#ffe2c6', SHAVED = '#e9dcd0', HAIR = '#1f2430', HAORI = '#1e3a8a', KIMONO = '#475569',
      GOLD = '#f5b301', INK = '#2b2b2b', CHEEK = '#ff9db0', SAKURA = '#f9a8d4';

  function eyes(kind) {
    switch (kind) {
      case 'smile':   // ^ ^
        return '<path d="M68 92 q10 -12 20 0" class="ln"/><path d="M112 92 q10 -12 20 0" class="ln"/>';
      case 'closed':  // > <（大笑い）
        return '<path d="M68 86 l14 6 l-14 6" class="ln"/><path d="M132 86 l-14 6 l14 6" class="ln"/>';
      case 'down':    // ごめんなさい
        return '<path d="M68 90 q10 8 20 0" class="ln"/><path d="M112 90 q10 8 20 0" class="ln"/>';
      case 'big':
        return '<circle cx="78" cy="90" r="11" fill="#fff" stroke="' + INK + '" stroke-width="3"/><circle cx="78" cy="90" r="5" fill="' + INK + '"/>' +
               '<circle cx="122" cy="90" r="11" fill="#fff" stroke="' + INK + '" stroke-width="3"/><circle cx="122" cy="90" r="5" fill="' + INK + '"/>';
      case 'up':      // 考え中（右上を見る）
        return '<ellipse cx="80" cy="88" rx="6" ry="8" fill="' + INK + '"/><circle cx="83" cy="84" r="2.2" fill="#fff"/>' +
               '<ellipse cx="124" cy="88" rx="6" ry="8" fill="' + INK + '"/><circle cx="127" cy="84" r="2.2" fill="#fff"/>';
      default:        // ふつう（まばたきする）
        return '<g class="blink"><ellipse cx="78" cy="91" rx="6.5" ry="9" fill="' + INK + '"/><circle cx="80" cy="87" r="2.4" fill="#fff"/>' +
               '<ellipse cx="122" cy="91" rx="6.5" ry="9" fill="' + INK + '"/><circle cx="124" cy="87" r="2.4" fill="#fff"/></g>';
    }
  }

  function brows(kind) {   // サムライらしい太い眉
    switch (kind) {
      case 'up':   return '<path d="M64 66 q12 -10 26 -4" class="brow"/><path d="M110 62 q14 -6 26 4" class="brow"/>';
      case 'sad':  return '<path d="M64 72 q14 -2 24 -12" class="brow"/><path d="M112 60 q10 10 24 12" class="brow"/>';
      case 'one':  return '<path d="M66 74 l22 -2" class="brow"/><path d="M110 64 q14 -8 26 0" class="brow"/>';
      case 'firm': return '<path d="M64 66 l26 8" class="brow"/><path d="M136 66 l-26 8" class="brow"/>';
      default:     return '<path d="M64 70 l26 3" class="brow"/><path d="M136 70 l-26 3" class="brow"/>';
    }
  }

  function mouth(kind, open) {
    if (open > 0.05) {   // 話している（口の開き 0〜1）
      var ry = 3 + 11 * open;
      return '<ellipse cx="100" cy="122" rx="' + (9 + 5 * open).toFixed(1) + '" ry="' + ry.toFixed(1) + '" fill="#7a2230"/>' +
             '<ellipse cx="100" cy="' + (122 + ry * 0.45).toFixed(1) + '" rx="' + (5 + 2 * open).toFixed(1) + '" ry="' + (ry * 0.35).toFixed(1) + '" fill="#ff7a8a"/>';
    }
    switch (kind) {
      case 'big':   return '<path d="M80 114 q20 26 40 0 z" fill="#7a2230"/><path d="M88 124 q12 8 24 0" fill="#ff7a8a"/>';
      case 'o':     return '<ellipse cx="100" cy="124" rx="7" ry="9" fill="#7a2230"/>';
      case 'wavy':  return '<path d="M84 124 q4 -5 8 0 t8 0 t8 0 t8 0" class="ln thin"/>';
      case 'flat':  return '<path d="M90 122 h20" class="ln thin"/>';
      case 'small': return '<path d="M92 122 q8 5 16 0" class="ln thin"/>';
      default:      return '<path d="M84 116 q16 16 32 0" class="ln"/>';
    }
  }

  // 表情ごとの部品
  var FACES = {
    idle:      { eyes: 'normal', brows: 'normal', mouth: 'smile' },
    neutral:   { eyes: 'normal', brows: 'normal', mouth: 'small' },
    listening: { eyes: 'normal', brows: 'up', mouth: 'small', tilt: -7, extra: 'waves' },
    thinking:  { eyes: 'up', brows: 'one', mouth: 'flat', tilt: 5, extra: 'dots' },
    speaking:  { eyes: 'normal', brows: 'normal', mouth: 'smile' },
    happy:     { eyes: 'smile', brows: 'normal', mouth: 'big', cheeks: true, extra: 'sparkle' },
    laugh:     { eyes: 'closed', brows: 'up', mouth: 'big', cheeks: true, extra: 'ha' },
    surprised: { eyes: 'big', brows: 'up', mouth: 'o', extra: 'bang' },
    worried:   { eyes: 'normal', brows: 'sad', mouth: 'wavy', extra: 'sweat' },
    apologize: { eyes: 'down', brows: 'sad', mouth: 'small', bow: true, extra: 'sweat' },
    explain:   { eyes: 'normal', brows: 'one', mouth: 'smile', hand: 'point', extra: 'chart' },
    cheer:     { eyes: 'smile', brows: 'firm', mouth: 'big', cheeks: true, hand: 'fist', extra: 'bang' },
  };

  function sakura(x, y, r) {   // 桜の花びら（5 枚）
    var out = '<g transform="translate(' + x + ' ' + y + ')">';
    for (var i = 0; i < 5; i++) {
      out += '<ellipse cx="0" cy="' + (-r) + '" rx="' + (r * 0.6) + '" ry="' + r + '" fill="' + SAKURA + '" transform="rotate(' + (i * 72) + ')"/>';
    }
    return out + '<circle r="' + (r * 0.35) + '" fill="#fde047"/></g>';
  }

  function extra(kind) {
    switch (kind) {
      case 'waves':   return '<g class="pulse" stroke="#3b82f6" stroke-width="3" fill="none" stroke-linecap="round"><path d="M26 86 q-8 10 0 20"/><path d="M16 80 q-12 16 0 32"/></g>';
      case 'dots':    return '<g fill="#94a3b8" class="pulse"><circle cx="152" cy="30" r="5"/><circle cx="168" cy="18" r="7"/><circle cx="188" cy="8" r="9"/></g>';
      case 'sparkle': return '<g class="pulse">' + sakura(28, 44, 7) + sakura(172, 52, 5) + sakura(176, 20, 4) + '</g>';
      case 'ha':      return '<text x="138" y="36" font-size="20" font-weight="800" fill="#dc2626" class="pulse">わはは</text>';
      case 'bang':    return '<g class="pulse"><path d="M172 18 l-4 34" stroke="#dc2626" stroke-width="7" stroke-linecap="round"/><circle cx="165" cy="64" r="4.5" fill="#dc2626"/></g>';
      case 'sweat':   return '<path d="M152 58 q8 12 0 18 q-8 -6 0 -18z" fill="#60a5fa" class="pulse"/>';
      case 'chart':   return '<g transform="translate(4 128)"><rect x="0" y="0" width="42" height="34" rx="4" fill="#fffbeb" stroke="#d6c7a1" stroke-width="2"/>' +
                             '<rect x="7" y="19" width="7" height="10" fill="#f87171"/><rect x="18" y="12" width="7" height="17" fill="#dc2626"/><rect x="29" y="5" width="7" height="24" fill="' + HAORI + '"/></g>';
      default:        return '';
    }
  }

  function arm(path) {   // 羽織の袖
    return '<path d="' + path + '" stroke="' + HAORI + '" stroke-width="16" stroke-linecap="round" fill="none"/>';
  }

  function hand(kind) {
    if (kind === 'point') {   // 扇子で指し示す
      return '<g>' + arm('M146 174 q20 -20 18 -46') +
        '<g transform="translate(166 124) rotate(25)"><path d="M0 0 L-22 -34 A40 40 0 0 1 22 -34 Z" fill="#fef3c7" stroke="#b45309" stroke-width="2"/>' +
        '<path d="M0 0 L-11 -38 M0 0 L0 -40 M0 0 L11 -38" stroke="#b45309" stroke-width="1.5"/><circle cx="0" cy="-26" r="7" fill="#dc2626"/></g>' +
        '<circle cx="164" cy="128" r="9" fill="' + SKIN + '"/></g>';
    }
    if (kind === 'fist') {    // えいえいおー（閉じた扇子を掲げる）
      return '<g>' + arm('M150 174 q16 -28 10 -58') +
        '<rect x="156" y="70" width="7" height="44" rx="3" fill="#92400e" transform="rotate(10 160 112)"/>' +
        '<circle cx="160" cy="112" r="11" fill="' + SKIN + '"/><path d="M154 108 h12 M154 113 h12" stroke="#e9b48f" stroke-width="2"/></g>';
    }
    return '';
  }

  // 紋付の羽織・着物・刀
  function body() {
    var kamon = function (x) {   // 家紋（丸に桜）
      return '<circle cx="' + x + '" cy="184" r="8.5" fill="#fff"/>' +
        sakura(x, 184, 3.4).replace(new RegExp(SAKURA, 'g'), HAORI).replace('#fde047', '#fff');
    };
    return '' +
      // 羽織
      '<path d="M42 216 q0 -60 58 -64 q58 4 58 64z" fill="' + HAORI + '"/>' +
      // 着物の衿（左前ではなく右前：見る人から見て右の衿が上）
      '<path d="M100 196 L78 154 L88 152 L100 178z" fill="' + KIMONO + '"/>' +
      '<path d="M100 196 L122 154 L112 152 L100 178z" fill="' + KIMONO + '"/>' +
      '<path d="M86 152 L100 180 L100 192 L80 154z" fill="#fff"/>' +
      '<path d="M114 152 L100 180 L100 192 L120 154z" fill="#f1f5f9"/>' +
      // 羽織の衿（黒）
      '<path d="M76 156 L98 214 L90 214 L70 160z M124 156 L102 214 L110 214 L130 160z" fill="#0f172a"/>' +
      kamon(64) + kamon(136) +
      // 羽織紐（白い房）
      '<path d="M92 200 h16" stroke="#fff" stroke-width="3"/><circle cx="100" cy="200" r="4.5" fill="#fff"/>' +
      // 刀の柄（左の腰から左上へ出る）
      '<g transform="translate(56 200) rotate(210)">' +
        '<rect x="-2" y="-8" width="6" height="16" rx="2" fill="' + GOLD + '"/>' +
        '<rect x="4" y="-5" width="36" height="10" rx="3" fill="#1f2937"/>' +
        '<path d="M8 -4 l4 8 l4 -8 l4 8 l4 -8 l4 8 l4 -8 l4 8" stroke="#e5e7eb" stroke-width="1.4" fill="none"/>' +
        '<rect x="38" y="-5.5" width="5" height="11" rx="2" fill="' + GOLD + '"/></g>';
  }

  // 頭：月代（さかやき）・ちょんまげ・もみあげ
  function head() {
    return '' +
      '<path d="M38 92 q-2 -52 62 -60 q64 8 62 60" fill="' + HAIR + '"/>' +
      '<circle cx="100" cy="96" r="62" fill="' + SKIN + '"/>' +
      // 剃った頭頂部
      '<path d="M56 62 q44 -40 88 0 q-44 -12 -88 0z" fill="' + SHAVED + '"/>' +
      // 横の髪・もみあげ
      '<path d="M38 100 q-4 -30 14 -44 q2 -2 6 4 q-10 16 -8 44 q-6 0 -12 -4z" fill="' + HAIR + '"/>' +
      '<path d="M162 100 q4 -30 -14 -44 q-2 -2 -6 4 q10 16 8 44 q6 0 12 -4z" fill="' + HAIR + '"/>' +
      // ちょんまげ（頭の上に前向きにのせる）と元結
      '<path d="M78 44 q6 -16 30 -14 q14 2 12 10 q-4 6 -12 4 q-16 -6 -26 6z" fill="' + HAIR + '"/>' +
      '<rect x="90" y="30" width="5" height="12" rx="1.5" fill="#fff" transform="rotate(-12 92 36)"/>';
  }

  function svg(expr, open, base) {
    var f = FACES[expr] || FACES.idle;
    // 話しているときは、直前の気持ちの顔のまま口だけ動かす
    var face = expr === 'speaking' && base && FACES[base] ? FACES[base] : f;
    var tilt = f.tilt || 0, bow = f.bow ? 8 : 0;
    return '' +
      '<svg viewBox="0 0 200 220" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="' + expr + '">' +
      '<style>.ln{fill:none;stroke:' + INK + ';stroke-width:4;stroke-linecap:round;stroke-linejoin:round}.thin{stroke-width:3.2}.brow{fill:none;stroke:' + HAIR + ';stroke-width:6;stroke-linecap:round}</style>' +
      '<ellipse cx="100" cy="212" rx="60" ry="6" fill="rgba(0,0,0,.12)"/>' +
      body() +
      '<g transform="translate(0 ' + bow + ') rotate(' + tilt + ' 100 150)">' +
        head() +
        brows(face.brows) + eyes(face.eyes) +
        (face.cheeks ? '<ellipse cx="62" cy="110" rx="10" ry="6" fill="' + CHEEK + '" opacity=".7"/><ellipse cx="138" cy="110" rx="10" ry="6" fill="' + CHEEK + '" opacity=".7"/>' : '') +
        mouth(face.mouth, expr === 'speaking' ? open : 0) +
      '</g>' +
      hand(face.hand || f.hand) +
      extra(f.extra || (expr === 'speaking' && base && FACES[base] ? FACES[base].extra : '')) +
      '</svg>';
  }

  function Character(el) {
    this.el = el;
    this.images = {};
    try { this.images = JSON.parse(el.getAttribute('data-images') || '{}'); } catch (e) { this.images = {}; }
    this.expr = el.getAttribute('data-expression') || 'idle';
    this.base = 'neutral';
    this.open = 0;
    this.render();
  }
  Character.prototype.set = function (expr) {
    if (!FACES[expr]) return;
    if (expr !== 'speaking' && expr !== 'listening' && expr !== 'thinking' && expr !== 'idle') this.base = expr;
    if (expr === this.expr) return;
    this.expr = expr;
    this.el.setAttribute('data-expression', expr);
    this.render();
  };
  Character.prototype.mouth = function (level) {   // 0〜1。話しているときの口の開き
    var o = Math.max(0, Math.min(1, level));
    if (Math.abs(o - this.open) < 0.08) return;
    this.open = o;
    if (this.expr === 'speaking' && !this.images.speaking) this.render();
  };
  Character.prototype.render = function () {
    var img = this.images[this.expr];
    if (img) {
      this.el.innerHTML = '<img src="' + img + '" alt="' + this.expr + '">';
      this.el.classList.toggle('talking', this.expr === 'speaking' && this.open > 0.1);
      return;
    }
    this.el.innerHTML = svg(this.expr, this.open, this.base);
  };

  window.ConciergeCharacter = Character;
  window.ConciergeCharacterExpressions = Object.keys(FACES);

  document.addEventListener('DOMContentLoaded', function () {
    var els = document.querySelectorAll('[data-character]');
    for (var i = 0; i < els.length; i++) {
      if (!els[i]._character) els[i]._character = new Character(els[i]);
    }
  });
})();
