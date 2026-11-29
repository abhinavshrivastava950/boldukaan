import { registerCard } from './registry.js';
import { formatMoney, h, rupees } from './ui.js';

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
