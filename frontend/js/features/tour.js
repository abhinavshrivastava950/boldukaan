import { formatMoney, h } from '../ui.js';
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
    caption: 'Review three sample notifications. The repeated receipt counts once, and Sita’s payment goes to khata.',
    text: 'You received ₹350.00. UPI Ref: DEMO3501\n'
      + 'You received ₹150.00 from Sita. UPI Ref: DEMO1502\n'
      + 'You received ₹350.00. UPI Ref: DEMO3501',
    bulkUpi: true,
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
    caption: 'Record Ramesh’s ₹150 cash repayment. The day close separates it from sales.',
    text: 'Ramesh ne 150 nakad diye',
    intent: 'record_payment',
    review: true,
  },
  {
    title: 'Close the day without bills',
    caption: 'Count ₹4,200 in the drawer and review the day’s sales estimate.',
    text: 'Aaj galle mein chaar hazaar do sau hai.',
    intent: 'galla.count',
    review: true,
  },
];

export function mountTour(root, { send, reset, state, reply, dismissReply }) {
  let visible = false;
  let view = 'welcome';
  let index = 0;
  let pending = null;
  let requestId = null;
  let closingEstimate = null;
  let busy = false;
  let message = '';
  const home = document.createComment('Judge tour position');
  root.before(home);
  const replySheet = reply.parentElement;
  const replyBody = reply.querySelector('.reply-sheet-body');

  function positionTour() {
    const inReply = visible && (view === 'step' || view === 'done') && !replySheet.hidden;
    if (inReply && root.parentElement !== replyBody) replyBody.prepend(root);
    if (!inReply && root.previousSibling !== home) home.after(root);
  }

  new MutationObserver(positionTour).observe(replySheet, { attributes: true, attributeFilter: ['hidden'] });

  function show(nextView) {
    view = nextView;
    message = '';
    if (view === 'intro' || view === 'welcome') dismissReply();
    draw(true);
  }

  function clear() {
    view = 'welcome';
    index = 0;
    pending = null;
    requestId = null;
    closingEstimate = null;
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
    closingEstimate = null;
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
    const bulkUpi = !pending && step.bulkUpi === true;
    const result = await send(pending?.send ?? step.text, {
      source: bulkUpi ? 'share' : 'button',
      language: step.language ?? 'hi-IN',
      pendingId: pending?.pending_id,
      id: requestId,
      bulkUpi,
      liveResult: true,
    });
    busy = false;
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
        if (index === steps.length - 1) {
          closingEstimate = result.card?.sales_estimate?.total_paise;
          if (result.state.today.bills_count !== 0 || !result.card?.show_estimate || !Number.isInteger(closingEstimate)) {
            message = 'The counter did not return a no-bill sales estimate. Restart the tour to try again.';
            draw(true);
            return;
          }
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

  function button(label, say, onclick, primary = false) {
    return h('button', { class: primary ? 'btn btn--primary' : 'btn', type: 'button', 'data-say': say,
      onclick, disabled: busy }, label);
  }

  function draw(moveFocus = false) {
    root.hidden = !visible;
    positionTour();
    if (!visible) return;
    if (view === 'welcome') {
      const launch = button([
        h('span', { lang: 'hi' }, 'देखिए कैसे चलता है'),
        h('span', { class: 'tour-english', lang: 'en' }, 'Take the 60-second tour'),
      ], 'देखिए कैसे चलता है|dekhiye kaise chalta hai|take the tour|take the 60-second tour', () => show('intro'));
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
      ? 'Closed with zero itemised bills. The counter reply shows the full breakdown.'
      : 'This resets the demo shop. Each button sends a line to the counter, so you can follow along without a mic.');
    const controls = view === 'intro'
      ? [button('Start fresh demo', 'नया डेमो शुरू करें|naya demo shuru karein|start fresh demo', begin, true),
        button('Cancel', 'रद्द करें|radd karein|cancel', () => show('welcome'))]
      : view === 'done'
        ? [button('Restart tour', 'टूर फिर शुरू करें|tour phir shuru karein|restart tour', () => show('intro'), true),
          button('Done', 'हो गया|ho gaya|done', () => show('welcome'))]
        : [button(pending ? 'Confirm · Haan' : 'Run this line', pending ? 'हाँ|haan|yes|confirm' : 'यह बात चलाएँ|yeh baat chalayein|run this line', run, true),
          message ? button('Restart tour', 'टूर फिर शुरू करें|tour phir shuru karein|restart tour', () => show('intro'))
            : button('Exit tour', 'टूर बंद करें|tour band karein|exit tour', () => show('welcome'))];
    root.replaceChildren(h('section', { class: 'tour-card', 'aria-labelledby': 'judge-tour-title', 'aria-busy': busy },
      h('header', { class: 'tour-head' }, title,
        step ? h('p', { class: 'tour-progress' }, `Step ${index + 1} of ${steps.length}`) : null),
      view === 'done' ? h('dl', { class: 'tour-estimate' },
        h('dt', {}, 'Estimated sales'), h('dd', { class: 'num' }, formatMoney(closingEstimate / 100))) : null,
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
    open() {
      if (visible) show('intro');
    },
    sync(state) {
      const available = Boolean(state?.shop?.is_demo && !state.shop.locked
        && state.features?.upi?.today && state.features?.galla?.sales_estimate);
      if (available === visible) return;
      visible = available;
      clear();
    },
  };
}
