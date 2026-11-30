export function createEars(root, stop) {
  const view = document.createElement('section');
  view.className = 'ears-mode';
  view.hidden = true;
  view.setAttribute('popover', 'manual');
  view.setAttribute('aria-labelledby', 'ears-title');
  view.innerHTML = '<header><h2 id="ears-title"><span lang="hi">सुन रहा है</span> <span>Ears mode</span></h2>'
    + '<button type="button" class="btn" data-say="stop ears mode|exit ears mode|band karo|बंद करो">बंद करें <span>Stop</span></button></header>'
    + '<p class="ears-status" role="status"></p><div class="ears-content">'
    + '<p class="ears-heard"></p><p class="ears-answer" aria-live="polite"></p></div>';
  root.append(view);
  view.querySelector('button').addEventListener('click', stop);
  const status = view.querySelector('.ears-status');
  const heard = view.querySelector('.ears-heard');
  const answer = view.querySelector('.ears-answer');
  function put(node, text) {
    if (node.textContent !== text) node.textContent = text;
    node.hidden = !text;
  }
  return {
    show() {
      if (!view.hidden && view.matches(':popover-open')) view.hidePopover();
      view.hidden = false;
      view.showPopover?.();
    },
    hide() {
      if (!view.hidden && view.matches(':popover-open')) view.hidePopover();
      view.hidden = true;
    },
    update({ mode, transcript, reply }) {
      put(status, mode);
      put(heard, transcript);
      put(answer, reply);
    },
  };
}
