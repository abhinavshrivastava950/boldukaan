import assert from 'node:assert/strict';
import { test } from 'node:test';

const elements = new Map();
globalThis.document = {
  hidden: true,
  querySelector(id) {
    if (!elements.has(id)) {
      const classes = new Set();
      elements.set(id, {
        classList: { toggle: (value, enabled) => enabled ? classes.add(value) : classes.delete(value) },
        classes,
      });
    }
    return elements.get(id);
  },
};
globalThis.matchMedia = () => ({ matches: true });
globalThis.cancelAnimationFrame = () => {};

const { renderToday, renderTodayPayments } = await import('../js/today.js');

test('Home shows its empty hook only when all four amounts are zero', () => {
  const today = { sales_total_paise: 0, cash_total_paise: 0, upi_received_paise: 0, udhaar_given_paise: 0 };
  renderToday({ today }, false, true);
  assert.equal(elements.get('#today').classes.has('is-empty'), true);
  assert.equal(elements.get('#today-empty').hidden, false);

  renderToday({ today: { ...today, upi_received_paise: 7500 } }, false, true);
  assert.equal(elements.get('#today').classes.has('is-empty'), false);
  assert.equal(elements.get('#today-empty').hidden, true);
  assert.equal(elements.get('#today-upi').textContent, '₹75');
});

test('Home and chart refresh use the saved close without counting unclassified UPI as sales', () => {
  const state = {
    today: { cash_total_paise: 0, upi_received_paise: 50000 },
    features: {
      galla: {
        today: { basis: 'count', sales_paise: 442000, cash_sales_paise: 399000 },
        close_today: { record: { estimate: {
          estimated_paid_sales_paise: 407000, cash_paise: 407000, unclassified_paise: 35000,
        } } },
      },
    },
  };
  renderToday(state, false, true);
  renderTodayPayments(state, { cash_paise: 10, upi_paise: 10 });
  assert.equal(elements.get('#today-sales-label').textContent, 'Bikri (close se)');
  assert.equal(elements.get('#today-sales').textContent, '₹4,070');
  assert.equal(elements.get('#today-cash').textContent, '₹4,070');
  assert.equal(elements.get('#today-upi').textContent, '₹500');
  assert.equal(elements.get('#today-sales-unclassified').textContent, '₹350 UPI baaki');

  state.features.galla.close_today.record.update = { evidence: {
    estimated_paid_sales_paise: 442000, cash_paise: 407000, unclassified_paise: 0,
  } };
  renderToday(state, false, true);
  renderTodayPayments(state, { cash_paise: 10, upi_paise: 10 });
  assert.equal(elements.get('#today-sales-label').textContent, 'Bikri (close se)');
  assert.equal(elements.get('#today-sales').textContent, '₹4,420');
  assert.equal(elements.get('#today-cash').textContent, '₹4,070');
  assert.equal(elements.get('#today-upi').textContent, '₹500');
  assert.equal(elements.get('#today-sales-unclassified').hidden, true);
});
