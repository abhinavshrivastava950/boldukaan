import { api } from './api.js';
import { $, h, scrollBehavior, spokenAliases } from './ui.js';

const CREATE_OPTION = '__create_shop__';

export function createShopControls(changeShop, toast) {
  const picker = $('#shop-picker');
  const shopName = $('#shop-name');
  const lockView = $('#khata-unlock');
  const unlock = pinForm('owner-pin', 'Unlock khata', 'current-password', 'खाता खोलें|khata unlock karein|unlock khata');
  const pin = pinForm('new-pin', 'Save PIN', 'new-password', 'पिन रखें|PIN rakhein|save PIN');
  const unlockMessage = h('p', { class: 'shop-form-status', role: 'status' });
  const create = h('form', { class: 'shop-form' },
    textField('new-shop-name', 'Shop name', 'name', 'दुकान का नाम|dukaan ka naam|shop name'),
    textField('new-shop-owner', 'Owner name', 'owner', 'मालिक का नाम|maalik ka naam|owner name'),
    h('button', { type: 'submit', class: 'btn btn--primary',
      'data-say': 'नई दुकान बनाएँ|nayi dukaan banayein|create shop' }, 'Create shop'),
  );
  const createSection = h('section', { class: 'shop-settings', hidden: true },
    h('h2', { class: 'card-title' }, 'Start a new empty shop'), create,
  );
  const clearPin = h('button', { type: 'button', class: 'btn', 'data-say': 'पिन हटाएँ|PIN hatayein|remove PIN' }, 'Remove PIN');
  const pinTitle = h('h2', { class: 'card-title' }, 'Khata PIN');
  const pinNotice = h('p', { class: 'card-sub' }, 'Unlock khata to change the PIN.');
  const pinSection = h('section', { class: 'shop-settings', hidden: true }, pinTitle, pin, clearPin, pinNotice);
  const settings = h('div', {}, createSection, pinSection);
  let shops = null;
  let current;
  let request = 0;

  lockView.append(
    h('p', { class: 'card-sub' }, 'Khata dekhne ke liye owner PIN daaliye.'),
    unlock, unlockMessage,
  );

  function drawPicker() {
    const available = shops !== null && current?.id != null;
    picker.hidden = !available;
    shopName.hidden = available;
    createSection.hidden = !available;
    if (!available) return;
    const id = String(current.id);
    const choices = shops.some((shop) => String(shop.id) === id) ? shops : [...shops, current];
    picker.replaceChildren(...choices.map((shop) => {
      const kind = Boolean(shop.is_demo) ? 'Demo dukaan (namoona data)' : 'Apni dukaan';
      return h('option', { value: shop.id,
        'data-say': spokenAliases(shop.name, `${shop.name} चुनें`, `switch to ${shop.name}`),
      }, `${kind} · ${shop.name}`);
    }), h('option', { value: CREATE_OPTION,
      'data-say': 'नई दुकान बनाएँ|apni dukaan banayein|nayi dukaan|create a shop',
    }, '+ Apni dukaan banayein'));
    picker.value = id;
    picker.setAttribute('aria-label', Boolean(current.is_demo)
      ? 'Dukaan badlein · Demo dukaan abhi chuni hai'
      : 'Dukaan badlein · Apni dukaan abhi chuni hai');
  }

  async function refresh() {
    const version = ++request;
    try {
      const value = await api('/api/shops', { cache: 'no-store' });
      if (version !== request) return;
      const list = Array.isArray(value) ? value : value?.shops;
      shops = Array.isArray(list) ? list : null;
    } catch (error) {
      if (version !== request) return;
      if (error.status === 404 || error.status === 405) shops = null;
    }
    drawPicker();
  }

  function sync(shop) {
    const locked = shop?.locked === true;
    if (shop?.id !== current?.id || locked !== (current?.locked === true)) {
      unlock.reset();
      pin.reset();
      unlockMessage.textContent = '';
    }
    if (shop?.id !== current?.id || shop?.name !== current?.name || shop?.is_demo !== current?.is_demo) {
      current = shop;
      drawPicker();
    } else {
      current = shop;
    }
    lockView.hidden = !locked;
    pinSection.hidden = typeof shop?.pin_set !== 'boolean';
    pin.hidden = locked;
    pinNotice.hidden = !locked;
    clearPin.hidden = locked || !shop?.pin_set;
    pinTitle.textContent = shop?.pin_set ? 'Change khata PIN' : 'Set khata PIN';
  }

  picker.addEventListener('change', async () => {
    const selected = picker.value;
    if (selected === CREATE_OPTION) {
      // Not a shop: keep the current shop selected and open the new-shop form.
      if (current) picker.value = String(current.id);
      document.getElementById('create-shop-btn')?.click();
      return;
    }
    if (selected === String(current?.id)) return;
    const changed = await changeShop(`/api/shops/${encodeURIComponent(selected)}/select`, undefined, 'Shop nahi badli.');
    if (!changed && current) picker.value = String(current.id);
  });

  create.addEventListener('submit', async (event) => {
    event.preventDefault();
    const values = new FormData(create);
    const name = values.get('name').trim();
    const owner = values.get('owner').trim();
    if (!name || !owner) {
      toast('Shop aur owner ka naam likhiye.', 'error');
      return;
    }
    if (await changeShop('/api/shops', { name, owner }, 'Nayi shop nahi bani.')) create.reset();
  });

  pin.addEventListener('submit', async (event) => {
    event.preventDefault();
    const value = pin.elements.pin.value;
    pin.reset();
    if (await changeShop('/api/shops/current/pin', { pin: value }, 'PIN save nahi hua.')) toast('PIN save ho gaya.');
  });

  clearPin.addEventListener('click', async () => {
    if (!window.confirm('Remove the PIN from this shop’s khata?')) return;
    if (await changeShop('/api/shops/current/pin', { pin: null }, 'PIN nahi hata.')) toast('PIN hata diya.');
  });

  unlock.addEventListener('submit', async (event) => {
    event.preventDefault();
    const value = unlock.elements.pin.value;
    unlock.reset();
    unlockMessage.textContent = '';
    const changed = await changeShop('/api/unlock', { pin: value }, 'PIN se khata nahi khula.');
    if (!changed || current?.locked) {
      unlockMessage.textContent = 'Khata nahi khula. PIN phir daaliye.';
      unlock.elements.pin.focus();
    } else {
      $('#khata-title').focus();
    }
  });

  async function openCreate() {
    if (shops === null) await refresh();
    if (createSection.hidden) return false;
    createSection.scrollIntoView({ behavior: scrollBehavior(), block: 'center' });
    create.elements.namedItem('name')?.focus({ preventScroll: true });
    return true;
  }

  return { refresh, sync, settings, openCreate };
}

function textField(id, label, name, say) {
  return h('label', { for: id }, label, h('input', { id, name, type: 'text', required: true, 'data-say': say }));
}

function pinForm(id, action, autocomplete, say) {
  return h('form', { class: 'shop-form' },
    h('label', { for: id }, 'PIN',
      h('input', { id, name: 'pin', type: 'password', inputmode: 'numeric',
        pattern: '[0-9]+', autocomplete, required: true, 'data-say': 'पिन लिखें|PIN likhein|PIN field' })),
    h('button', { type: 'submit', class: 'btn btn--primary', 'data-say': say }, action),
  );
}
