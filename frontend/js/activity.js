import { $, formatWhen, h, icon, langOf } from './ui.js';

const els = {
  activityList: $('#activity-list'),
  activityEmpty: $('#activity-empty'),
};
let activityIds = null;
const ACTIVITY_STATUS = { done: 'Done', asked: 'Asked a question', failed: 'Not understood' };

export function renderActivity(rows = [], firstPaint) {
  const seen = firstPaint ? null : activityIds;
  els.activityList.replaceChildren(
    ...rows.map((row) => {
      const isNew = seen !== null && !seen.has(row.id);
      const pct = Math.round(Math.min(Math.max(Number(row.confidence) || 0, 0), 1) * 100);
      return h(
        'li',
        { class: `act act--${row.status}${isNew ? ' is-new' : ''}` },
        h('span', { class: 'act-dot', 'aria-hidden': 'true' }),
        h(
          'div',
          { class: 'act-body' },
          h(
            'div',
            { class: 'act-head' },
            h('p', { class: 'act-heard', lang: langOf(row.heard) }, h('q', {}, row.heard)),
            h('time', { class: 'act-time', datetime: row.at }, formatWhen(row.at)),
          ),
          h(
            'p',
            { class: 'act-flow' },
            icon('arrow', 'icon act-arrow'),
            h('code', { class: 'intent' }, row.intent),
            h('span', { class: 'num' }, `${pct}%`),
            h('span', { class: 'sr-only' }, ACTIVITY_STATUS[row.status] ?? row.status),
          ),
          h('p', { class: 'act-reply' }, row.reply),
        ),
      );
    }),
  );
  activityIds = new Set(rows.map((row) => row.id));
  els.activityEmpty.hidden = rows.length > 0;
}
