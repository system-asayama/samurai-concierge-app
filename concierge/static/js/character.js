/* キャラクター（12 の表情）。
 * 絵（PNG など）を static/character/<表情>.png に置くとそちらを使い、無い表情は下の SVG で描く。
 * 表情: idle listening thinking speaking / neutral happy laugh surprised worried apologize explain cheer
 */
(function () {
  'use strict';

  var SKIN = '#ffe2c6', HAIR = '#1f2430', SUIT = '#1e3a8a', GOLD = '#f5b301', INK = '#2b2b2b', CHEEK = '#ff9db0';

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

  function brows(kind) {
    switch (kind) {
      case 'up':   return '<path d="M66 68 q12 -8 24 -2" class="ln thin"/><path d="M110 66 q12 -6 24 2" class="ln thin"/>';
      case 'sad':  return '<path d="M66 72 q12 -2 22 -10" class="ln thin"/><path d="M112 62 q10 8 22 10" class="ln thin"/>';
      case 'one':  return '<path d="M68 74 q10 -4 20 0" class="ln thin"/><path d="M110 66 q12 -6 24 0" class="ln thin"/>';
      case 'firm': return '<path d="M66 70 l22 4" class="ln thin"/><path d="M134 70 l-22 4" class="ln thin"/>';
      default:     return '<path d="M68 72 q10 -5 20 0" class="ln thin"/><path d="M112 72 q10 -5 20 0" class="ln thin"/>';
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

  function extra(kind) {
    switch (kind) {
      case 'waves':   return '<g class="pulse" stroke="#3b82f6" stroke-width="3" fill="none" stroke-linecap="round"><path d="M28 86 q-8 10 0 20"/><path d="M18 80 q-12 16 0 32"/></g>';
      case 'dots':    return '<g fill="#94a3b8" class="pulse"><circle cx="150" cy="30" r="5"/><circle cx="166" cy="18" r="7"/><circle cx="186" cy="8" r="9"/></g>';
      case 'sparkle': return '<g fill="' + GOLD + '" class="pulse"><path d="M30 40 l4 10 l10 4 l-10 4 l-4 10 l-4 -10 l-10 -4 l10 -4z"/><path d="M168 44 l3 7 l7 3 l-7 3 l-3 7 l-3 -7 l-7 -3 l7 -3z"/></g>';
      case 'ha':      return '<text x="150" y="40" font-size="22" font-weight="700" fill="#ef4444" class="pulse">ハハ</text>';
      case 'bang':    return '<g class="pulse"><path d="M170 20 l-4 34" stroke="#ef4444" stroke-width="7" stroke-linecap="round"/><circle cx="163" cy="66" r="4.5" fill="#ef4444"/></g>';
      case 'sweat':   return '<path d="M150 58 q8 12 0 18 q-8 -6 0 -18z" fill="#60a5fa" class="pulse"/>';
      case 'chart':   return '<g transform="translate(150 132)"><rect x="0" y="0" width="44" height="36" rx="5" fill="#fff" stroke="#cbd5e1" stroke-width="2"/>' +
                             '<rect x="7" y="20" width="7" height="10" fill="#60a5fa"/><rect x="18" y="13" width="7" height="17" fill="#3b82f6"/><rect x="29" y="6" width="7" height="24" fill="' + SUIT + '"/></g>';
      default:        return '';
    }
  }

  function hand(kind) {
    if (kind === 'point') return '<g><path d="M146 170 q12 -24 4 -44" stroke="' + SUIT + '" stroke-width="14" stroke-linecap="round" fill="none"/><circle cx="150" cy="122" r="9" fill="' + SKIN + '"/><path d="M152 116 l6 -14" stroke="' + SKIN + '" stroke-width="6" stroke-linecap="round"/></g>';
    if (kind === 'fist')  return '<g><path d="M150 172 q14 -26 10 -54" stroke="' + SUIT + '" stroke-width="14" stroke-linecap="round" fill="none"/><circle cx="160" cy="112" r="11" fill="' + SKIN + '"/><path d="M154 108 h12 M154 113 h12" stroke="#e9b48f" stroke-width="2"/></g>';
    return '';
  }

  function svg(expr, open, base) {
    var f = FACES[expr] || FACES.idle;
    // 話しているときは、直前の気持ちの顔のまま口だけ動かす
    var face = expr === 'speaking' && base && FACES[base] ? FACES[base] : f;
    var tilt = f.tilt || 0, bow = f.bow ? 8 : 0;
    return '' +
      '<svg viewBox="0 0 200 220" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="' + expr + '">' +
      '<style>.ln{fill:none;stroke:' + INK + ';stroke-width:4;stroke-linecap:round;stroke-linejoin:round}.thin{stroke-width:3.2}</style>' +
      '<ellipse cx="100" cy="212" rx="60" ry="6" fill="rgba(0,0,0,.12)"/>' +
      // 体（ジャケット・襟・蝶ネクタイ）
      '<path d="M44 214 q0 -58 56 -62 q56 4 56 62z" fill="' + SUIT + '"/>' +
      '<path d="M84 152 l16 26 l16 -26z" fill="#fff"/>' +
      '<path d="M86 160 l14 8 l-14 8z M114 160 l-14 8 l14 8z" fill="' + GOLD + '"/><circle cx="100" cy="168" r="4" fill="#d49b00"/>' +
      hand(face.hand || f.hand) +
      '<g transform="translate(0 ' + bow + ') rotate(' + tilt + ' 100 150)">' +
        // ちょんまげ・髪
        '<path d="M92 26 q8 -16 16 0 q4 10 -8 12 q-12 -2 -8 -12z" fill="' + HAIR + '"/>' +
        '<rect x="94" y="32" width="12" height="8" rx="2" fill="#e11d48"/>' +
        '<circle cx="100" cy="96" r="64" fill="' + SKIN + '"/>' +
        '<path d="M36 90 q2 -56 64 -58 q62 2 64 58 q-8 -26 -24 -34 q-40 14 -80 0 q-16 8 -24 34z" fill="' + HAIR + '"/>' +
        brows(face.brows) + eyes(face.eyes) +
        (face.cheeks ? '<ellipse cx="62" cy="110" rx="10" ry="6" fill="' + CHEEK + '" opacity=".7"/><ellipse cx="138" cy="110" rx="10" ry="6" fill="' + CHEEK + '" opacity=".7"/>' : '') +
        mouth(face.mouth, expr === 'speaking' ? open : 0) +
      '</g>' +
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
