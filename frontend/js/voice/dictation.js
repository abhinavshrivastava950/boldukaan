const inputTypes = new Set(['insertText', 'insertFromPaste', 'insertReplacementText']);

export function textField(node) {
  return node?.matches?.('textarea, input[type="text"], input:not([type])')
    && !node.disabled && !node.readOnly ? node : null;
}

export function insertDictation(field, transcript) {
  const start = field.selectionStart ?? field.value.length;
  const end = field.selectionEnd ?? start;
  const limit = field.maxLength;
  const available = limit < 0 ? Infinity : limit - (field.value.length - (end - start));
  const insertion = transcript.slice(0, Math.max(0, available));
  if (!insertion) return;
  field.setRangeText(insertion, start, end, 'end');
  field.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText', data: insertion }));
}

export function watchDictation({ onUpdate }) {
  const dictation = new WeakSet();
  const automatic = new WeakSet();
  const pending = new WeakMap();
  const recentKeys = new WeakMap();

  document.addEventListener('keydown', (event) => {
    const field = textField(event.target);
    if (!field) return;
    if (event.key.length === 1 || ['Backspace', 'Delete'].includes(event.key)) {
      recentKeys.set(field, performance.now());
      automatic.delete(field);
      clearTimeout(pending.get(field));
    }
  }, true);

  document.addEventListener('input', (event) => {
    const field = textField(event.target);
    if (!field) return;
    const lastKey = recentKeys.get(field) ?? -Infinity;
    const inserted = event.data ?? '';
    const keyboardEdit = performance.now() - lastKey < 160;
    const burst = inserted.trim().length > 1 || event.inputType !== 'insertText';
    if (event.isTrusted && !event.isComposing && !keyboardEdit && burst && inputTypes.has(event.inputType)) {
      dictation.add(field);
      automatic.add(field);
    }
    if (!field.value.trim()) dictation.delete(field);
    clearTimeout(pending.get(field));
    onUpdate(field, dictation.has(field));
    if (dictation.has(field) && automatic.has(field)) {
      pending.set(field, setTimeout(() => onUpdate(field, true, { settled: true }), 1100));
    }
  }, true);

  return {
    source(field) {
      return dictation.has(field) ? 'flow' : 'text';
    },
    suspend(field) {
      clearTimeout(pending.get(field));
      automatic.delete(field);
    },
    forget(field) {
      clearTimeout(pending.get(field));
      dictation.delete(field);
      automatic.delete(field);
    },
  };
}
