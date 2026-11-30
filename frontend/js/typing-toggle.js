// On phones the capsule is the input; a small keyboard button inside it opens the typed field.
const button = document.getElementById('capsule-keyboard');
const input = document.getElementById('cmd-input');

if (button && input) {
  const set = (open) => {
    document.body.classList.toggle('typing-open', open);
    button.setAttribute('aria-expanded', String(open));
    if (open) requestAnimationFrame(() => input.focus());
  };
  button.addEventListener('click', () => set(!document.body.classList.contains('typing-open')));
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      set(false);
      button.focus();
    }
  });
}
