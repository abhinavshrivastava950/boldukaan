export function mountSharedCommand(root, send) {
  const params = new URLSearchParams(location.hash.slice(1));
  if (!params.has('share')) return;
  const form = document.createElement('form');
  form.className = 'voice-share card';
  form.innerHTML = '<strong>Shared command</strong>'
    + '<label>Check what we received<textarea name="command" rows="3" maxlength="500" required></textarea></label>'
    + '<p role="status"></p><div><button class="btn btn--primary" type="submit">Run command</button> '
    + '<button class="btn" type="button">Cancel</button></div>';
  const field = form.elements.namedItem('command');
  const status = form.querySelector('[role="status"]');
  const submit = form.querySelector('[type="submit"]');
  const cancel = form.querySelector('[type="button"]');
  field.value = params.get('share').trim();
  function validate() {
    const length = field.value.trim().length;
    status.textContent = length > 500 ? 'Shorten this to 500 characters before running it.'
      : length === 0 ? 'Type a command or share text from another app.' : '';
    submit.disabled = length === 0 || length > 500;
  }
  field.addEventListener('input', validate);
  function close() {
    history.replaceState(null, '', location.pathname + location.search);
    form.remove();
  }
  cancel.addEventListener('click', close);
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (submit.disabled) return;
    submit.disabled = true;
    cancel.disabled = true;
    field.readOnly = true;
    try {
      if (await send(field.value.trim(), { source: 'share' })) {
        close();
        return;
      }
      status.textContent = 'Command could not be sent. Try again.';
    } finally {
      submit.disabled = false;
      cancel.disabled = false;
      field.readOnly = false;
    }
  });
  root.append(form);
  validate();
}
