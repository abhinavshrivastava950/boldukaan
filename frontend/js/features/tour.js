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
    caption: 'Review the sample notifications. The repeated receipt counts once, Sita’s payment goes to khata, and another ₹150 stays to classify.',
    text: 'You received ₹350.00. UPI Ref: DEMO3501\n'
      + 'You received ₹150.00 from Sita. UPI Ref: DEMO1502\n'
      + 'You received ₹150.00. UPI Ref: DEMO1503\n'
      + 'You received ₹350.00. UPI Ref: DEMO3501',
    bulkUpi: true,
    language: 'en-IN',
    intent: 'upi.bulk',
    review: true,
  },
  {
    title: 'Close today without bills',
    caption: 'One sentence creates four editable entries: \u20b9500 opening cash, \u20b9260 dairy payout, Ramesh\u2019s \u20b9150 cash repayment, and a \u20b94,200 drawer count. Confirm once to save the close.',
    text: 'Subah 500 the, doodh wale ko 260 diye, Ramesh ne 150 purana udhaar cash diya, aur ab galle mein 4200 hain.',
    intent: 'counter_batch',
    review: true,
  },
];

export function mountTour(root, { send, reset, state, dismissReply }) {
  let visible = false;
  let view = 'welcome';
  let index = 0;
  let pending = null;
  let requestId = null;
  let closingEstimate = null;
  let closingUnclassified = 0;
  let closingDate = null;
  let sitaBefore = null;
  let sitaProof = null;
  // A negative khata balance is money the customer paid in advance, not a minus amount.
  const khataBalance = (paise) => paise > 0 ? `${formatMoney(paise / 100)} due`
    : paise < 0 ? `${formatMoney(-paise / 100)} advance` : `${formatMoney(0)} (settled)`;
  let sitaChoice = null;
  let saleReceiptId = null;
  let tourPhase = null;
  let busy = false;
  let message = '';
  const home = document.createComment('Judge tour position');
  const barSlot = document.querySelector('#tour-bar-slot');
  root.before(home);

  function positionTour() {
    const inBar = visible && (view === 'step' || view === 'done');
    if (inBar && barSlot && root.parentElement !== barSlot) barSlot.append(root);
    else if (!inBar && root.previousSibling !== home) home.after(root);
  }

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
    closingUnclassified = 0;
    closingDate = null;
    sitaBefore = null;
    sitaProof = null;
    sitaChoice = null;
    saleReceiptId = null;
    tourPhase = null;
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
    closingUnclassified = 0;
    closingDate = null;
    sitaBefore = (startingState.khata?.customers ?? []).find((customer) => /sita/i.test(customer.name))?.balance_paise ?? null;
    sitaProof = null;
    sitaChoice = null;
    saleReceiptId = null;
    tourPhase = null;
    show('step');
  }

  async function run() {
    if (busy) return;
    const current = state()?.pending;
    const tourQuestionIsOpen = pending && current?.kind === 'confirm' && current.prompt === pending.prompt;
    if (current && !tourQuestionIsOpen) {
      busy = true;
      message = '';
      draw();
      const dismissed = await send('nahi', { source: 'button', language: 'hi-IN', liveResult: true });
      busy = false;
      if (!dismissed?.ok || dismissed.state?.pending) {
        message = 'The open question could not be cleared. Tap Next to try again.';
        draw(true);
        return;
      }
      pending = null;
      requestId = null;
      sitaChoice = null;
      sitaProof = null;
      tourPhase = null;
    }
    const step = steps[index];
    if (tourPhase === 'sita-choice' && sitaChoice) {
      busy = true;
      draw();
      const result = await send(`UPI bulk choose ${sitaChoice.batch_id} ${sitaChoice.row_id} ${sitaChoice.customer_id}`, {
        source: 'button', language: 'en-IN', id: newRequestId(), liveResult: true,
      });
      busy = false;
      const action = result?.actions?.find(({ send }) => send === 'haan');
      if (result?.ok && result.state.pending?.kind === 'confirm' && action) {
        pending = { ...action, prompt: result.state.pending.prompt };
        tourPhase = 'sita-confirm';
        draw(true);
        return;
      }
      message = 'Sita’s account choice could not be reviewed. Tap Next to try again.';
      draw(true);
      return;
    }
    if (tourPhase === 'sita-proof') {
      const receipt = (state()?.features?.upi?.inbox ?? []).find((row) => row.reference === 'DEMO3501'
        && row.amount_paise === 35000 && !row.classification_id && row.matched === false);
      if (!receipt) {
        message = 'The ₹350 receipt could not be found to classify as sales.';
        draw(true);
        return;
      }
      saleReceiptId = receipt.id;
      busy = true;
      draw();
      const result = await send(`UPI classify ${saleReceiptId} sale`, {
        source: 'button', language: 'en-IN', id: newRequestId(), liveResult: true,
      });
      busy = false;
      if (result?.ok && result.state?.pending?.kind === 'confirm') {
        const action = result.actions?.find(({ send }) => send === 'haan');
        if (action) {
          pending = { ...action, prompt: result.state.pending.prompt };
          tourPhase = 'sale-confirm';
          draw(true);
          return;
        }
      }
      message = 'The ₹350 receipt could not be reviewed as sales. Tap Next to try again.';
      draw(true);
      return;
    }
    if (tourPhase === 'sale-proof') {
      pending = null;
      tourPhase = null;
      sitaProof = null;
      saleReceiptId = null;
      index += 1;
      show(index === steps.length ? 'done' : 'step');
      return;
    }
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
    if (step.bulkUpi && pending && result.ok && result.intent === 'confirm'
        && tourPhase !== 'sita-confirm') {
      const row = result.card?.type === 'upi.bulk' && result.card.rows?.find((entry) => entry.needs_choice
        && entry.choices?.some((choice) => /sita/i.test(choice.label)));
      const choice = row?.choices?.find((entry) => /sita/i.test(entry.label));
      if (row && choice) {
        pending = null;
        sitaChoice = { batch_id: result.card.batch_id, row_id: row.row_id, customer_id: choice.id };
        tourPhase = 'sita-choice';
        draw(true);
        return;
      }
    }
    if (step.bulkUpi && pending && tourPhase === 'sita-confirm' && result.ok
        && result.intent === 'confirm' && result.status === 'done') {
      const sitaAfter = (result.state.khata?.customers ?? []).find((customer) => /sita/i.test(customer.name))?.balance_paise;
      if (Number.isInteger(sitaBefore) && Number.isInteger(sitaAfter)) {
        sitaProof = { before: sitaBefore, after: sitaAfter };
        pending = null;
        tourPhase = 'sita-proof';
        draw(true);
        return;
      }
    }
    if (step.bulkUpi && pending && tourPhase === 'sale-confirm' && result.ok
        && result.intent === 'confirm' && result.status === 'done') {
      pending = null;
      tourPhase = 'sale-proof';
      draw(true);
      return;
    }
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
          const savedClose = result.card?.type === 'galla.close_saved' && result.card.kind === 'close';
          closingEstimate = result.card?.estimate?.estimated_paid_sales_paise;
          closingUnclassified = result.card?.estimate?.unclassified_paise;
          closingDate = result.card?.business_date;
          if (result.state.today.bills_count !== 0 || !savedClose || !Number.isInteger(closingEstimate)
              || !Number.isInteger(closingUnclassified) || !closingDate) {
            message = 'The close estimate could not be checked. Tap Next to try again.';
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
    message = 'This step returned an unexpected reply. Tap Next to try again.';
    draw(true);
  }

  function button(label, onclick, primary = false, aliases = label) {
    return h('button', { class: primary ? 'btn btn--primary' : 'btn', type: 'button', onclick, disabled: busy,
      'data-say': aliases }, label);
  }

  function draw(moveFocus = false) {
    root.hidden = !visible;
    positionTour();
    if (!visible) return;
    if (view === 'welcome') {
      const launch = button([
        h('span', { lang: 'hi' }, '60 second demo dekhein'),
        h('span', { class: 'tour-english', lang: 'en' }, 'See the 60-second demo'),
      ], open);
      launch.classList.add('tour-launch', 'btn-demo-tour');
      launch.dataset.say = '60 second demo|saath second demo dekhein|demo dekhao|show the 60-second demo'
        + '|demo dikhaen|sekends ka demo dikhaen|sekands ka demo dikhaen';
      root.replaceChildren(launch);
      if (moveFocus) launch.focus();
      return;
    }
    const step = view === 'step' ? steps[index] : null;
    const title = h('h2', { id: 'judge-tour-title', class: 'sr-only', tabindex: '-1' },
      step?.title ?? (view === 'done' ? 'Tour complete' : 'Take the 60-second tour'),
    );
    const caption = step?.caption ?? (view === 'done'
      ? 'Closed with zero itemised bills. The counter reply shows the full breakdown.'
      : 'This resets the demo shop. Each button sends a line to the counter, so you can follow along without a mic.');
    const controls = view === 'intro'
      ? [button('Start fresh demo', begin, true, 'Naya demo shuru|Start fresh demo'),
        button('Cancel', () => show('welcome'), false, 'Radd karein|Cancel')]
      : view === 'done'
        ? [button('Restart tour', () => show('intro'), true, 'Tour phir shuru|Restart tour'),
          button('Done', () => show('welcome'), false, 'Ho gaya|Done')]
        : [tourPhase === 'sita-choice' ? button('Sita Devi ka khata', run, true, 'Sita ka khata chunein|Choose Sita Devi account')
          : button(tourPhase === 'sita-proof' ? 'Next' : pending ? 'Next · Haan' : 'Next', run, true,
            tourPhase === 'sita-proof' ? 'Aage chalein|Continue'
              : pending ? 'Haan, pakka karein|Confirm'
                : 'Agla kadam|Next'),
          button('Exit', () => show('welcome'), false, 'Tour band karein|Exit')];
    const captionText = view === 'done'
      ? `Close saved for ${closingDate}. Estimated paid sales ${formatMoney(closingEstimate / 100)}; ${formatMoney(closingUnclassified / 100)} UPI remains to classify.`
      : tourPhase === 'sita-choice' ? 'Choose Sita Devi’s khata for ₹150. The repeated ₹350 receipt counts once.'
        : tourPhase === 'sita-proof' && sitaProof
          ? `Sita’s khata changed from ${khataBalance(sitaProof.before)} to ${khataBalance(sitaProof.after)} after her ₹150 UPI receipt. Next, classify ₹350 as today’s sale.`
          : tourPhase === 'sale-proof' ? '₹350 is today’s sale. The other ₹150 UPI receipt remains unclassified.'
          : message || (pending ? `Step ${index + 1} of ${steps.length} · ${pending.prompt}`
            : `Step ${index + 1} of ${steps.length} · ${step?.title ?? title.textContent}: ${caption}`);
    root.replaceChildren(h('section', { class: 'tour-card tour-bar-caption', 'aria-labelledby': 'judge-tour-title', 'aria-busy': busy },
      title,
      step ? h('p', { class: 'tour-progress sr-only' }, `Step ${index + 1} of ${steps.length}`) : null,
      h('p', { class: 'tour-caption' }, captionText),
      h('div', { class: 'tour-actions' }, controls),
    ));
    if (moveFocus) title.focus({ preventScroll: true });
  }

  function open() {
    if (visible) show('intro');
  }

  return {
    clear,
    open,
    sync(state) {
      const available = Boolean(state?.shop?.is_demo && !state.shop.locked
        && state.features?.upi?.today && state.features?.galla?.sales_estimate);
      if (available === visible) return;
      visible = available;
      clear();
    },
  };
}
