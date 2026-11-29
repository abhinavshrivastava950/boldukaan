import { registerCard } from './registry.js';
import { formatMoney, h, rupees } from './ui.js';
import { loadQr } from './upi-qr.js';

const paymentLabels = { cash: 'Cash', upi: 'UPI', udhaar: 'Udhaar' };

registerCard('bill.split', (card) => {
  const money = (paise) => formatMoney(rupees(paise));
  return h('section', { class: 'card payment-card', 'aria-label': 'Split payment' },
    h('h3', { class: 'card-title' }, 'Split payment'),
    h('dl', { class: 'payment-breakdown' },
      card.payments.map((payment) => h('div', {},
        h('dt', {}, paymentLabels[payment.mode] ?? payment.mode,
          payment.customer_name ? h('span', { class: 'card-sub' }, payment.customer_name) : null),
        h('dd', { class: 'num' }, money(payment.amount_paise)),
      )),
      h('div', { class: 'payment-total' },
        h('dt', {}, 'Total'), h('dd', { class: 'num' }, money(card.total_paise))),
    ),
  );
});

registerCard('upi.qr', (card) => {
  const qr = h('div', { class: 'upi-qr', hidden: true });
  const link = upiLink(card.upi_url);
  const status = h('p', { class: 'card-sub', role: 'status' });
  loadQr(qr, card.svg_url).then((loaded) => {
    if (!loaded && !link) status.textContent = 'UPI QR nahi khul paaya.';
  });
  return h('section', { class: 'card payment-card', 'aria-label': 'UPI payment' },
    h('h3', { class: 'card-title' }, 'UPI payment'),
    h('p', { class: 'num' }, formatMoney(rupees(card.amount_paise))),
    qr, status,
    link ? h('a', { class: 'btn', href: link }, 'Open UPI app') : null,
  );
});

function upiLink(value) {
  try {
    const url = new URL(value);
    return url.protocol === 'upi:' && url.hostname === 'pay' ? url.href : null;
  } catch {
    return null;
  }
}
