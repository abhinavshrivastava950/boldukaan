import { renderActivity } from './activity.js';
import { renderBill } from './bill.js';
import { renderToday } from './today.js';
import { $ } from './ui.js';

const els = {
  activity: $('#activity'),
};

export function renderCounter(state, highlight, firstPaint) {
  renderBill(state.bill, state.shop, highlight, firstPaint, Boolean(state.pending));
  renderToday(state, highlight?.type === 'today', firstPaint);
  const locked = state.shop?.locked === true;
  els.activity.hidden = locked;
  renderActivity(locked ? [] : state.activity, firstPaint);
}
