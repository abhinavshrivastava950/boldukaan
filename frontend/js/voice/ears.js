export function createEars(root, stop, send = () => {}) {
  const view = document.createElement('section');
  view.className = 'ears ears-mode';
  view.hidden = true;
  view.setAttribute('popover', 'manual');
  view.setAttribute('aria-labelledby', 'ears-title');
  view.innerHTML = '<header><h2 id="ears-title"><span lang="hi">सुन रहा है</span> <span>Ears mode</span></h2>'
    + '<button type="button" class="btn ears-exit" data-say="सुनना बंद करें|ears band karo|stop ears mode|exit ears mode|close ears" aria-label="Exit ears mode">बंद करें <span>Stop</span></button></header>'
    + '<p class="ears-status ears-state" data-state="sleeping" role="status"></p><div class="ears-content">'
    + '<p class="ears-heard" aria-live="polite"></p><p class="ears-reply ears-answer" aria-live="polite"></p></div>'
    + '<div class="ears-actions"></div>';
  root.append(view);
  view.querySelector('button').addEventListener('click', stop);
  const status = view.querySelector('.ears-status');
  const heard = view.querySelector('.ears-heard');
  const answer = view.querySelector('.ears-answer');
  const actions = view.querySelector('.ears-actions');
  function put(node, text) {
    if (node.textContent !== text) node.textContent = text;
    node.hidden = !text;
  }
  return {
    show() {
      if (!view.hidden && view.matches(':popover-open')) view.hidePopover();
      view.hidden = false;
      document.body.dataset.ears = 'on';
      view.showPopover?.();
    },
    hide() {
      if (!view.hidden && view.matches(':popover-open')) view.hidePopover();
      view.hidden = true;
      delete document.body.dataset.ears;
    },
    update({ mode, transcript, reply, asking = false }) {
      put(status, mode);
      put(heard, transcript);
      put(answer, reply);
      const normalized = String(mode ?? '').toLowerCase();
      status.dataset.state = normalized.includes('jawab bol') ? 'speaking'
        : normalized.includes('samajh') ? 'thinking' : normalized.includes('suni') || normalized.includes('listening') ? 'listening'
          : normalized.includes('pooch') ? 'asking' : 'sleeping';
      if (asking) status.dataset.state = 'asking';
      actions.replaceChildren(...(asking ? [
        ['Haan', 'हाँ|haan|yes|confirm', 'haan'], ['Nahi', 'नहीं|nahi|no|cancel', 'nahi'],
      ].map(([label, aliases, command]) => {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn';
        button.dataset.say = aliases;
        button.textContent = label;
        button.addEventListener('click', () => send(command, 'button'));
        return button;
      }) : []));
    },
  };
}
