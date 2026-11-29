import { registerCard, registerView } from '../registry.js';
import { h } from '../ui.js';

function link(label, href, primary = false) {
  return h('a', { class: primary ? 'btn btn--primary' : 'btn', href,
    target: '_blank', rel: 'noopener noreferrer' }, label);
}

function khataRow(customer, ctx) {
  const actions = h('div', { class: 'online-actions' });
  const button = h('button', { type: 'button', class: 'btn', 'aria-label': `${customer.name} ka khata link dekhein`, onclick: async () => {
    button.disabled = true;
    try {
      const shared = await ctx.api(`/api/online/khata/${customer.id}/link`, { method: 'POST' });
      actions.replaceChildren(link('Khata kholein', shared.url), link('WhatsApp par share karein', shared.share_url, true));
      if (actions.isConnected) actions.firstElementChild.focus();
    } catch (error) {
      ctx.toast(error.message, 'error');
    } finally {
      button.disabled = false;
    }
  } }, 'Khata ka link dekhein');
  actions.append(button);
  return h('li', {}, h('strong', {}, customer.name), actions);
}

registerCard('online.share', (card) => h('div', { class: 'upi-qr online-share' },
  h('img', { src: card.qr, alt: 'Dukaan ka QR', width: 180, height: 180 }),
  link('WhatsApp par share karein', card.share_url, true),
));

registerView({
  id: 'online',
  render: (state, ctx) => {
    const online = state.features?.online;
    return h('section', { class: 'card online-view' },
      h('header', { class: 'card-head' }, h('h1', { class: 'card-title' }, 'Dukaan Online')),
      online ? [
        online.has_items === false ? h('p', { class: 'empty' },
          'Dukaan ke page par abhi koi saamaan nahi hai. Pehle stock jodiye.',
        ) : null,
        h('div', { class: 'upi-qr' },
          h('img', { src: '/api/online/qr.svg', alt: 'Dukaan ka QR', width: 180, height: 180 }),
          h('div', { class: 'online-actions' },
            link('Dukaan kholein', online.url),
            h('button', { type: 'button', class: 'btn btn--primary',
              onclick: () => ctx.send('dukaan ka link do', { source: 'button' }) }, 'Dukaan ka link share karein'),
          ),
        ),
        h('h2', { class: 'card-title' }, 'Grahakon ke khata link'),
        online.customers.length
          ? h('ul', { class: 'online-khata-links' }, online.customers.map((customer) => khataRow(customer, ctx)))
          : h('p', { class: 'empty' }, 'Abhi koi khata nahi hai. Pehla udhaar likhenge to yahan khata link milega.'),
      ] : h('p', { class: 'empty' }, 'Khata ke link dekhne ke liye dukaan ka PIN daliye.'),
    );
  },
});
