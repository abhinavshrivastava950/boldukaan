import { registerCard, registerView } from '../registry.js';
import { h } from '../ui.js';

registerCard('online.share', (card) => h('div', { class: 'upi-qr' },
  h('img', { src: card.qr, alt: 'Dukaan ka QR', width: 180, height: 180 }),
  h('a', { class: 'action action--primary', href: card.share_url, target: '_blank', rel: 'noopener noreferrer' },
    'WhatsApp par share karein'),
));

registerView({
  id: 'online',
  render: (state, ctx) => {
    const url = state.features?.online?.url;
    return h('section', { class: 'card upi-stack' },
      h('header', { class: 'card-head' }, h('h1', { class: 'card-title' }, 'Dukaan Online')),
      url ? h('div', { class: 'upi-actions' },
        h('a', { class: 'action', href: url, target: '_blank', rel: 'noopener noreferrer' }, 'Dukaan kholein'),
        h('button', { type: 'button', class: 'action action--primary',
          onclick: () => ctx.send('dukaan ka link do', { source: 'button' }) }, 'Link aur QR share karein'),
      ) : null,
    );
  },
});
