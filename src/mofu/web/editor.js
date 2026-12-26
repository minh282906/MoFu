// The lines of a page, selection, reordering, undo/redo and edit state — kept apart from the DOM.
'use strict';

const EDITOR = (() => {
  const UNDO_LIMIT = 100;
  const union = (a, b) => !a ? b : !b ? a : [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[2], b[2]), Math.max(a[3], b[3])];
  const joinNotes = (...notes) => notes.filter(Boolean).join('\n') || undefined;
  const isContiguous = sel => sel.length <= 1 || sel.every((v, k) => k === 0 || v === sel[k - 1] + 1);

  function create(){
    let lines = [], unread = false, current = -1, anchor = -1, pickedRows = new Set();
    let history = new Map(), pageKey = null, undos = [], redos = [], typed = false, editOrigin = null;

    const clearSelection = () => {current = -1; anchor = -1; pickedRows = new Set()};
    const clearEdit = () => {typed = false; editOrigin = null};
    const remember = () => {undos.push(JSON.stringify(lines)); if (undos.length > UNDO_LIMIT) undos.shift(); redos.length = 0; typed = false};
    // Lines the user grouped stand next to each other and share a number, line.group; they are one item of the list.
    const span = i => {
      const g = lines[i]?.group; let a = i, b = i;
      if (g != null){
        while (lines[a - 1]?.group === g) a--;
        while (lines[b + 1]?.group === g) b++;
      }
      return [a, b];
    };
    const rowsOf = i => {const [a, b] = span(i); return Array.from({length: b - a + 1}, (_, k) => a + k)};
    const pickItem = i => new Set(i >= 0 && lines[i] ? rowsOf(i) : []);
    const freshGroup = () => Math.max(0, ...lines.map(l => l.group ?? 0)) + 1;
    // the nearest place at or after p that is not inside a group
    const between = p => p > 0 && lines[p] && span(p)[0] < p ? span(p)[1] + 1 : p;
    // one line alone is no group, two runs with one number are two groups, and the note stands under the last line
    function tidyGroups(){
      const met = new Set();
      for (let i = 0; i < lines.length; i++){
        if (lines[i].group == null) continue;
        const [a, b] = span(i), rows = lines.slice(a, b + 1);
        if (a === b) delete lines[a].group;
        else {
          if (met.has(rows[0].group)){const g = freshGroup(); rows.forEach(l => {l.group = g})}
          met.add(rows[0].group);
          const note = joinNotes(...rows.map(l => l.note));
          rows.forEach(l => {delete l.note});
          if (note) lines[b].note = note;
        }
        i = b;
      }
    }
    const talkEnd = () => {const first = lines.findIndex(l => l.sfx); return first < 0 ? lines.length : first};

    function normalizeOrder(keepSelection){
      const picked = lines[current];
      const keptRefs = keepSelection ? [...pickedRows].map(k => lines[k]).filter(Boolean) : [];
      const anchorRef = keepSelection && anchor >= 0 ? lines[anchor] : null;
      lines = [...lines.filter(l => !l.sfx), ...lines.filter(l => l.sfx)];
      tidyGroups();
      current = lines.indexOf(picked);
      if (keepSelection && keptRefs.length){
        pickedRows = new Set(keptRefs.map(r => lines.indexOf(r)).filter(k => k >= 0));
        anchor = anchorRef ? lines.indexOf(anchorRef) : current;
      } else {
        anchor = current;
        pickedRows = pickItem(current);
      }
      unread = false;
      clearEdit();
    }

    function applyMove(indices, items, insertAt, currentRef, anchorRef){
      remember();
      for (let k = indices.length - 1; k >= 0; k--) lines.splice(indices[k], 1);
      if (insertAt === null) lines.push(...items);
      else lines.splice(insertAt, 0, ...items);
      current = lines.indexOf(currentRef);
      anchor = lines.indexOf(anchorRef);
      pickedRows = new Set(items.map(it => lines.indexOf(it)));
      normalizeOrder(true);
    }

    function selectedIndices(fallback = current){
      if (pickedRows.size > 1 && pickedRows.has(fallback))
        return [...pickedRows].filter(k => lines[k]).sort((a, b) => a - b);
      return lines[fallback] ? rowsOf(fallback) : [];
    }

    function travel(from, to){
      if (!from.length) return false;
      to.push(JSON.stringify(lines));
      lines = JSON.parse(from.pop());
      clearEdit();
      unread = false;
      current = Math.min(current, lines.length - 1);
      anchor = current;
      pickedRows = pickItem(current);
      return true;
    }

    return {
      get lines(){return lines},
      get unread(){return unread},
      get current(){return current},
      get anchor(){return anchor},
      get pickedRows(){return pickedRows},
      get editOrigin(){return editOrigin},
      get typed(){return typed},
      get undoCount(){return undos.length},
      get redoCount(){return redos.length},
      isPicked: i => pickedRows.has(i),
      span,
      isOneItem: () => pickedRows.size > 0 && [...pickedRows].every(k => span(k)[0] === span(current)[0]),
      countItems: (sfx, end = lines.length) => lines.slice(0, end).filter((l, i) => !l.sfx === !sfx && span(i)[0] === i).length,
      isContiguous,
      selectedIndices,
      serialize: () => lines.map(l => ({
        s: l.s, box: l.box, sfx: !!l.sfx,
        ...(l.quad ? {quad: l.quad} : {}),
        ...(l.manual ? {manual: true} : {}),
        ...(l.hand ? {hand: true} : {}),
        ...(l.conf != null ? {conf: l.conf} : {}),
        ...(l.note ? {note: l.note} : {}),
        ...(l.group != null ? {group: l.group} : {}),
      })),
      loadPage(newLines, key = null){
        unread = newLines === null;
        lines = newLines ? newLines.map(l => ({...l})) : [];
        tidyGroups();
        if (key != null){
          pageKey = key;
          let entry = history.get(key);
          if (!entry){entry = {undos: [], redos: []}; history.set(key, entry)}
          undos = entry.undos; redos = entry.redos;
        } else {
          pageKey = null; undos = []; redos = [];
        }
        clearSelection();
        clearEdit();
      },
      clearHistory(){
        history.clear();
        pageKey = null; undos = []; redos = [];
      },
      dropHistory(key){
        if (key == null) return;
        history.delete(key);
        if (pageKey === key){pageKey = null; undos = []; redos = []}
      },
      replaceFromOcr(newLines, {keepUndo = false} = {}){
        if (keepUndo) remember();
        else {undos.length = 0; redos.length = 0}
        lines = newLines ? newLines.map(l => ({...l})) : [];
        unread = false;
        clearSelection();
        clearEdit();
      },
      select(i){
        current = i >= 0 ? Math.min(lines.length - 1, +i) : -1;
        anchor = current;
        pickedRows = pickItem(current);
      },
      focusPicked(i){
        if (pickedRows.has(i) && pickedRows.size > 1) current = i;
        else this.select(i);
      },
      selectRange(to, visibleIndices){
        if (to < 0 || !lines[to]) return false;
        const base = anchor >= 0 && lines[anchor] ? anchor : (current >= 0 ? current : to);
        anchor = base;
        const lo = Math.min(base, to), hi = Math.max(base, to);
        const visible = visibleIndices ? new Set(visibleIndices) : null;
        pickedRows = new Set();
        for (let k = lo; k <= hi; k++) if (!visible || visible.has(k)) rowsOf(k).forEach(r => pickedRows.add(r));
        if (!pickedRows.size) pickedRows.add(to);
        current = to;
        return true;
      },
      togglePick(i){
        if (i < 0 || !lines[i]) return false;
        if (pickedRows.has(i)){
          rowsOf(i).forEach(r => pickedRows.delete(r));
          if (!pickedRows.has(current)) current = pickedRows.size ? [...pickedRows].pop() : -1;
        } else {
          rowsOf(i).forEach(r => pickedRows.add(r));
          current = i;
        }
        anchor = current;
        return true;
      },
      clearSfxSelection(){
        for (const k of [...pickedRows]) if (!lines[k] || lines[k].sfx) pickedRows.delete(k);
        if (current >= 0 && (!lines[current] || lines[current].sfx))
          current = pickedRows.size ? [...pickedRows].pop() : -1;
        if (anchor >= 0 && (!lines[anchor] || lines[anchor].sfx))
          anchor = current;
      },
      resetTyping(){typed = false},
      beginEdit(i){typed = false; editOrigin = lines[i] ? {i, s: lines[i].s ?? ''} : null},
      endEdit(i){if (editOrigin && (i === undefined || editOrigin.i === i)) editOrigin = null},
      setText(i, text){
        if (!lines[i]) return false;
        if (!typed){remember(); typed = true}
        lines[i].s = text;
        unread = false;
        return true;
      },
      setNote(i, note){
        if (!lines[i]) return false;
        if (!typed){remember(); typed = true}
        if (note) lines[i].note = note; else delete lines[i].note;
        unread = false;
        return true;
      },
      discardEdit(i){
        if (editOrigin && editOrigin.i === i && lines[i] && lines[i].s !== editOrigin.s){
          lines[i].s = editOrigin.s;
          if (typed){undos.pop(); typed = false}
          editOrigin = null;
          unread = false;
          return {changed: true, text: lines[i].s};
        }
        editOrigin = null;
        return {changed: false};
      },
      undo: () => travel(undos, redos),
      redo: () => travel(redos, undos),
      removeLines(i = current){
        const targets = selectedIndices(i);
        if (!targets.length) return false;
        remember();
        for (let k = targets.length - 1; k >= 0; k--) lines.splice(targets[k], 1);
        current = lines.length ? Math.min(targets[0], lines.length - 1) : -1;
        normalizeOrder(false);
        return true;
      },
      moveLines(step){
        const sel = selectedIndices(current);
        if (!sel.length || !isContiguous(sel)) return false;
        const kind = !!lines[sel[0]].sfx;
        if (sel.some(k => !!lines[k].sfx !== kind)) return false;
        const edge = step < 0 ? sel[0] + step : sel[sel.length - 1] + step;
        if (!lines[edge] || !!lines[edge].sfx !== kind) return false;
        const moved = sel.map(k => lines[k]);
        const currentRef = lines[current], anchorRef = anchor >= 0 ? lines[anchor] : currentRef;
        const insertAt = step < 0 ? span(edge)[0] : span(edge)[1] + 1 - sel.length;
        applyMove(sel, moved, insertAt, currentRef, anchorRef);
        return true;
      },
      addLine(){
        remember();
        const sfx = !!lines[current]?.sfx;
        current = current >= 0 ? span(current)[1] + 1 : talkEnd();
        lines.splice(current, 0, {s: '', box: null, sfx});
        normalizeOrder(false);
        return current;
      },
      splitLine(i, at){
        if (!lines[i] || at <= 0 || at >= lines[i].s.length) return false;
        remember();
        const text = lines[i].s;
        lines[i] = {...lines[i], s: text.slice(0, at)};
        lines.splice(i + 1, 0, {...lines[i], s: text.slice(at), note: undefined});
        current = i + 1;
        normalizeOrder(false);
        return true;
      },
      joinWithPrevious(i){
        if (i <= 0 || !lines[i] || !lines[i - 1] || !lines[i - 1].sfx !== !lines[i].sfx) return null;
        remember();
        const joint = lines[i - 1].s.length;
        lines[i - 1] = {
          ...lines[i - 1],
          s: lines[i - 1].s + lines[i].s,
          box: union(lines[i - 1].box, lines[i].box),
          quad: undefined,
          note: joinNotes(lines[i - 1].note, lines[i].note),
        };
        lines.splice(i, 1);
        current = i - 1;
        normalizeOrder(false);
        return joint;
      },
      // what grouping would do to the lines picked: 'group', 'ungroup' (they are one group) or '' (nothing)
      groupAction(){
        const sel = selectedIndices(current);
        if (sel.length < 2 || sel.some(k => !lines[k].sfx !== !lines[sel[0]].sfx)) return '';
        const [a, b] = span(sel[0]);
        return b - a + 1 === sel.length && b === sel[sel.length - 1] ? 'ungroup' : 'group';
      },
      toggleGroup(){
        const action = this.groupAction(), sel = selectedIndices(current);
        if (!action) return '';
        const g = freshGroup(), items = sel.map(k => {
          const {group, ...rest} = lines[k];
          return action === 'group' ? {...rest, group: g} : rest;
        });
        const at = sel.indexOf(current);
        applyMove(sel, items, sel[0], items[Math.max(0, at)], items[0]);
        return action;
      },
      dragToSfx(moving, from){
        if (!moving.length || moving.every(k => lines[k]?.sfx)) return false;
        const items = moving.map(k => ({...lines[k], sfx: true, ...(!lines[k].sfx ? {_prevTalkIdx: k} : {})}));
        const currentRef = items[moving.indexOf(from)] || items[0];
        applyMove(moving, items, null, currentRef, items[0]);
        return true;
      },
      dragToIndex(moving, from, targetIdx, dropAfter){
        if (!moving.length || !lines[targetIdx]) return 'ignore';
        const sfx = !!lines[targetIdx].sfx;
        const rawInsert = dropAfter ? span(targetIdx)[1] + 1 : span(targetIdx)[0];
        const insertAt = rawInsert - moving.filter(k => k < rawInsert).length;
        if (insertAt === moving[0] && moving.length === moving[moving.length - 1] - moving[0] + 1 && moving.every(k => !!lines[k]?.sfx === sfx))
          return 'noop';
        const items = moving.map(k => sfx
          ? {...lines[k], sfx: true, ...(!lines[k].sfx ? {_prevTalkIdx: k} : {})}
          : (({_prevTalkIdx, ...rest}) => ({...rest, sfx: false}))(lines[k]));
        const currentRef = items[moving.indexOf(from)] || items[0];
        applyMove(moving, items, insertAt, currentRef, items[0]);
        return 'moved';
      },
      appendReadLines(added){
        if (!added.length) return false;
        remember();
        lines.push(...added);
        current = lines.indexOf(added[0]);
        normalizeOrder(false);
        return true;
      },
      replaceLine(i, patch){
        if (!lines[i]) return false;
        remember();
        lines[i] = {...lines[i], ...patch};
        current = i;
        normalizeOrder(false);
        return true;
      },
      toggleSfx(indices = selectedIndices(current)){
        const targets = [...new Set(indices)].filter(k => lines[k]).sort((a, b) => a - b);
        if (!targets.length) return false;
        const makeSfx = !targets.every(k => lines[k].sfx);
        const curPos = targets.indexOf(current);
        const ancPos = targets.indexOf(anchor);
        if (makeSfx){
          const items = targets.map(k => ({...lines[k], sfx: true, ...(!lines[k].sfx ? {_prevTalkIdx: k} : {})}));
          applyMove(targets, items, null, items[curPos >= 0 ? curPos : 0], items[ancPos >= 0 ? ancPos : 0]);
          return 'sfx';
        }
        const entries = targets.map(k => {
          const {_prevTalkIdx, ...rest} = lines[k];
          return {item: {...rest, sfx: false}, prev: Number.isInteger(_prevTalkIdx) ? _prevTalkIdx : null};
        });
        const curItem = entries[curPos >= 0 ? curPos : 0].item;
        const ancItem = entries[ancPos >= 0 ? ancPos : 0].item;
        remember();
        for (let k = targets.length - 1; k >= 0; k--) lines.splice(targets[k], 1);
        const withPrev = entries.filter(e => e.prev !== null).sort((a, b) => a.prev - b.prev);
        const withoutPrev = entries.filter(e => e.prev === null);
        for (const {item, prev} of withPrev) {
          const at = Math.min(prev, talkEnd());
          lines.splice(lines[at - 1]?.group === item.group ? at : between(at), 0, item);
        }
        for (const {item} of withoutPrev) lines.splice(talkEnd(), 0, item);
        current = lines.indexOf(curItem);
        anchor = lines.indexOf(ancItem);
        pickedRows = new Set(entries.map(e => lines.indexOf(e.item)));
        normalizeOrder(true);
        return 'talk';
      },
      resetToOriginal(original){
        remember();
        lines = original.map(l => ({...l}));
        current = -1;
        normalizeOrder(false);
        return true;
      },
    };
  }

  return {create};
})();
