import { h } from '../ui.js';
import { newRequestId } from '../voice/offline.js';

const steps = [
  {
    title: 'Check a supplier deal',
    caption: 'Sharma promised two free packs. Check the shortage and the cost per pack before saving it.',
    text: 'Sharma Traders ne Surf ke das ke saath do free bole the. Nau sau saath rupaye ka bill hai, lekin das hi aaye.',
    intent: 'supplier.report',
    review: true,
  },
  {
    title: 'Prepare a supplier follow-up',
    caption: 'Prepare a WhatsApp draft that asks for the two missing packs.',
    text: 'Sharma ko message bhejo',
    intent: 'supplier.follow_up',
  },
  {
    title: 'Record UPI receipts together',
    caption: 'Review two sample UPI notifications from the shop. They count toward today’s UPI total.',
    text: 'You received ₹240.00 from Demo Payer. UPI Ref: TOURDEMO001\n'
      + 'You received ₹185.00 from Demo Payer. UPI Ref: TOURDEMO002',
    path: '/api/upi/bulk',
    language: 'en-IN',
    intent: 'upi.bulk',
    review: true,
  },
  {
    title: 'Write one line of udhaar',
    caption: 'Record ₹200 in Ramesh’s khata without opening a bill.',
    text: 'Ramesh ko 200 udhaar likho',
    intent: 'credit_amount',
    review: true,
  },
  {
    title: 'Record a cash collection',
    caption: 'Record Sita’s ₹150 repayment. Collections are accounted for separately at closing.',
    text: 'Sita ne 150 diye',
    intent: 'record_payment',
    review: true,
  },
  {
    title: 'Close the day without bills',
    caption: 'Count ₹4,200 in the drawer and review the day’s sales estimate.',
    text: 'aaj galle mein 4200 hai',
    intent: 'galla.count',
    review: true,
  },
];

export function mountTour(root, { send, readBack, reset, state }) {
  let visible = false;
  let view = 'welcome';
  let index = 0;
  let pending = null;
  let requestId = null;
  let busy = false;
  let message = '';

  function show(nextView) {
    view = nextView;
    message = '';
    draw(true);
  }

  function clear() {
    view = 'welcome';
    index = 0;
    pending = null;
    requestId = null;
    message = '';
    draw();
  }

  async function begin() {
    if (busy) return;
    busy = true;
    draw();
    const startingState = await reset();
    busy = false;
    if (!visible) return;
    if (!startingState || startingState.today.bills_count !== 0) {
      message = 'The demo could not start. Try again.';
      draw(true);
      return;
    }
    index = 0;
    pending = null;
    requestId = null;
    show('step');
  }

  async function run() {
    if (busy) return;
    const current = state()?.pending;
    const changedReview = pending && (current?.kind !== 'confirm' || current.prompt !== pending.prompt);
    if (changedReview || (!pending && !requestId && current)) {
      message = 'The counter has a different question open. Restart the tour to continue.';
      draw(true);
      return;
    }
    const step = steps[index];
    busy = true;
    message = '';
    draw();
    requestId ??= newRequestId();
    let result;
    try {
      result = step.path && !pending
        ? await readBack(step.path, { text: step.text }, { id: requestId })
        : await send(pending?.send ?? step.text, {
          source: 'button',
          language: step.language ?? 'hi-IN',
          pendingId: pending?.pending_id,
          id: requestId,
          liveResult: true,
        });
    } catch {
      result = null;
    } finally {
      busy = false;
    }
    if (!visible) return;
    if (!result) {
      message = 'The counter could not run this line. Try the same step again.';
      draw(true);
      return;
    }
    requestId = null;
    const expectedIntent = pending ? 'confirm' : step.intent;
    if (result.ok && result.intent === expectedIntent) {
      if (step.review && !pending && result.state.pending?.kind === 'confirm') {
        const action = result.actions.find(({ send }) => send === 'haan');
        if (action) {
          pending = { ...action, prompt: result.state.pending.prompt };
          draw(true);
          return;
        }
      } else if ((!step.review || pending) && result.status === 'done') {
        if (index === steps.length - 1 && result.state.today.bills_count !== 0) {
          message = 'A bill was recorded during the tour. Restart for the no-bill close.';
          draw(true);
          return;
        }
        pending = null;
        index += 1;
        show(index === steps.length ? 'done' : 'step');
        return;
      }
    }
    message = 'This step got a different reply. Check the counter or restart the tour.';
    draw(true);
  }

  function button(label, onclick, primary = false) {
    return h('button', { class: primary ? 'btn btn--primary' : 'btn', type: 'button', onclick, disabled: busy }, label);
  }

  function draw(moveFocus = false) {
    root.hidden = !visible;
    if (!visible) return;
    if (view === 'welcome') {
      const launch = button([
        h('span', { lang: 'hi' }, 'देखिए कैसे चलता है'),
        h('span', { class: 'tour-english', lang: 'en' }, 'Take the 60-second tour'),
      ], () => show('intro'));
      launch.classList.add('tour-launch');
      root.replaceChildren(launch);
      if (moveFocus) launch.focus();
      return;
    }
    const step = view === 'step' ? steps[index] : null;
    const title = h('h2', { id: 'judge-tour-title', class: 'card-title', tabindex: '-1' },
      step?.title ?? (view === 'done' ? 'Tour complete' : 'Take the 60-second tour'),
    );
    const caption = step?.caption ?? (view === 'done'
      ? 'You checked a supplier deal, recorded UPI and khata, and closed the day without bills.'
      : 'This resets the demo shop. Each button sends a line to the counter, so you can follow along without a mic.');
    const controls = view === 'intro'
      ? [button('Start fresh demo', begin, true), button('Cancel', () => show('welcome'))]
      : view === 'done'
        ? [button('Restart tour', () => show('intro'), true), button('Done', () => show('welcome'))]
        : [button(pending ? 'Confirm · Haan' : 'Run this line', run, true),
          button(message ? 'Restart tour' : 'Exit tour', () => show(message ? 'intro' : 'welcome'))];
    root.replaceChildren(h('section', { class: 'tour-card', 'aria-labelledby': 'judge-tour-title', 'aria-busy': busy },
      h('header', { class: 'tour-head' }, title,
        step ? h('p', { class: 'tour-progress' }, `Step ${index + 1} of ${steps.length}`) : null),
      h('p', { class: 'tour-caption' }, caption),
      message ? h('p', { class: 'tour-message', role: 'status' }, message) : null,
      h('div', { class: 'tour-actions' }, controls),
      step ? h('p', { class: 'tour-line', lang: pending ? 'hi-Latn' : (step.language ?? 'hi-Latn') },
        pending ? 'Haan' : step.text) : null,
    ));
    if (moveFocus) title.focus({ preventScroll: true });
  }

  return {
    clear,
    sync(state) {
      const available = Boolean(state?.shop?.is_demo && !state.shop.locked && state.features?.upi?.today);
      if (available === visible) return;
      visible = available;
      clear();
    },
  };
}
