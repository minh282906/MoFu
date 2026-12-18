// Where to cut a word's reading so that each kana stands over its own kanji (ま over 魔, おう over 王), for display
// only: the saved text keeps one reading per word. READINGS (readings.js) says how each kanji can be read; a
// reading that cannot be shared out that way (今日《きょう》, 女の人《リリさん》) stays over the whole word.
const FURIGANA = (() => {
  // compared loosely, one character for one: katakana as hiragana, small kana as large
  const plain = s => s.replace(/[ァ-ヶ]/g, c => String.fromCharCode(c.charCodeAt(0) - 96))
    .replace(/[ぁぃぅぇぉっゃゅょゎ]/g, c => 'あいうえおつやゆよわ'['ぁぃぅぇぉっゃゅょゎ'.indexOf(c)]);
  const VOICED = {か:'が',き:'ぎ',く:'ぐ',け:'げ',こ:'ご',さ:'ざ',し:'じ',す:'ず',せ:'ぜ',そ:'ぞ',た:'だ',ち:'じぢ',つ:'ずづ',て:'で',と:'ど',
    は:'ばぱ',ひ:'びぴ',ふ:'ぶぷ',へ:'べぺ',ほ:'ぼぽ'};
  const EXTRA_READINGS = {'染':'しみ', '兄':'にい'};
  const COMPOUND_SPLITS = {'可愛:かわい': ['か', 'わい']};
  // the shapes one kanji's reading takes inside a word: voiced at its start (人々 ひとびと), clipped at its end (学校 がっこう)
  function shapes(kanji, first, last){
    const out = new Set();
    const raw = [READINGS[kanji] || '', EXTRA_READINGS[kanji] || ''].join(' ').split(' ').filter(Boolean).map(plain);
    for (const reading of raw){
      const heads = [reading, ...(first ? [] : [...(VOICED[reading[0]] || '')].map(v => v + reading.slice(1)))];
      for (const r of heads){
        out.add(r);
        if (!last && r.length > 1 && 'つくちき'.includes(r[r.length - 1])) out.add(r.slice(0, -1) + 'つ');
      }
    }
    return [...out].sort((a, b) => b.length - a.length);
  }
  // the reading of each character of base, or null when it does not share out
  function split(base, reading){
    const special = COMPOUND_SPLITS[`${base}:${plain(reading)}`];
    if (special) return special;
    const chars = [...base], sound = plain(reading);
    if (chars.length <= 1) return null;
    function match(unknown){
      const dead = new Set();
      function from(i, j){
        if (i === chars.length) return j === sound.length ? [] : null;
        if (dead.has(i * 1000 + j)) return null;
        if (i === unknown){
          for (let end = j + 1; end <= sound.length; end++){
            const rest = from(i + 1, end);
            if (rest) return [reading.slice(j, end), ...rest];
          }
          dead.add(i * 1000 + j);
          return null;
        }
        const c = chars[i], kana = /[ぁ-ヿ]/.test(c);
        const choices = kana ? [plain(c)] : shapes(c === '々' && i ? chars[i - 1] : c, i === 0, i === chars.length - 1);
        for (const shape of choices){
          if (!sound.startsWith(shape, j)) continue;
          const rest = from(i + 1, j + shape.length);
          if (rest) return [kana ? '' : reading.slice(j, j + shape.length), ...rest];
        }
        dead.add(i * 1000 + j);
        return null;
      }
      return from(0, 0);
    }
    const exact = match(-1);
    if (exact) return exact;
    // when exactly one kanji is missing from READINGS (rare kanji like 楔 in 六楔臣), let it take the leftover kana if all others match
    const unknowns = chars.reduce((acc, c, i) => (/[一-鿿㐀-䶿]/.test(c) && !READINGS[c] ? [...acc, i] : acc), []);
    return unknowns.length === 1 ? match(unknowns[0]) : null;
  }
  // A reading over a whole word is spread across it, as the page prints it, so that it is seen to belong to all of
  // the word (透桜子《とおこ》). Not over Latin letters, and not when it is longer than the word has room for (two kana
  // to a character): the word's own characters would be pushed apart.
  const spread = (base, reading) => !/[A-Za-zＡ-Ｚａ-ｚ]/.test(base) && [...reading].length <= 2 * [...base].length;
  function html(base, reading){
    const parts = split(base, reading);
    if (!parts) return `<ruby${spread(base, reading) ? ' class="whole"' : ''}>${base}<rt>${reading}</rt></ruby>`;
    return `<ruby>${[...base].map((c, i) => `${c}<rt>${parts[i]}</rt>`).join('')}</ruby>`;
  }
  return {split, html};
})();
