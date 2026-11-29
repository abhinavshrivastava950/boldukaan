export function mountReplySheet(sheet) {
  const heading = sheet.querySelector('h2');
  const closeButton = sheet.querySelector('button');
  const body = sheet.querySelector('.reply-sheet-body');
  let opened = false;
  let previousFocus;

  function close(restoreFocus = true) {
    if (!opened) return;
    const restore = restoreFocus && sheet.contains(document.activeElement);
    opened = false;
    if (sheet.hidePopover && sheet.matches(':popover-open')) sheet.hidePopover();
    sheet.hidden = true;
    if (restore && previousFocus?.isConnected) previousFocus.focus();
  }

  closeButton.addEventListener('click', () => close());
  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || event.defaultPrevented || !opened || document.querySelector('dialog[open]')) return;
    event.preventDefault();
    close();
  });

  return {
    open({ focus = false, raise = false } = {}) {
      if (!opened || raise) body.scrollTop = 0;
      if (!opened) {
        previousFocus = document.activeElement;
        opened = true;
        sheet.hidden = false;
        if (sheet.showPopover) sheet.showPopover();
      } else if (raise && sheet.hidePopover && sheet.matches(':popover-open')) {
        sheet.hidePopover();
        sheet.showPopover();
      }
      if (focus) heading.focus({ preventScroll: true });
    },
    close,
  };
}
