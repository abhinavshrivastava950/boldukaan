// One voice capsule, two placements, never both: the hero of the Counter screen,
// docked at the bottom centre on every other screen.
const bar = document.getElementById('voice-bar');
const heroSlot = document.querySelector('[data-voice-slot="hero"]');
const dockSlot = document.querySelector('[data-voice-slot="docked"]');

if (bar && heroSlot && dockSlot) {
  let queued = false;

  const counterVisible = () => {
    const counter = document.getElementById('counter-view');
    return Boolean(counter?.isConnected && !counter.closest('[hidden]') && heroSlot.isConnected
      && !heroSlot.closest('[hidden]'));
  };

  const place = () => {
    queued = false;
    const hero = counterVisible();
    const target = hero ? heroSlot : dockSlot;
    if (bar.parentElement !== target) {
      const focused = bar.contains(document.activeElement) ? document.activeElement : null;
      target.append(bar);
      focused?.focus({ preventScroll: true });
    }
    const placement = hero ? 'hero' : 'docked';
    if (bar.dataset.placement !== placement) bar.dataset.placement = placement;
    if (document.body.dataset.voicePlacement !== placement) document.body.dataset.voicePlacement = placement;
  };

  const schedule = () => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(place);
  };

  new MutationObserver(schedule).observe(document.body, {
    subtree: true, childList: true, attributes: true, attributeFilter: ['hidden'],
  });
  place();
}
