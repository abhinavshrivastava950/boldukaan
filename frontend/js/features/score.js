import { registerCard, registerPanel } from '../registry.js';
import { h } from '../ui.js';

function summary(score) {
  const days = score.current_streak;
  return h('div', { class: 'score-summary' },
    score.today.every((mission) => !mission.progress)
      ? h('p', {}, 'Galla gin kar ya stock jod kar aaj ka score shuru karein.') : null,
    h('dl', { class: 'score-totals' },
      h('div', {}, h('dt', {}, 'Aaj'), h('dd', { class: 'num' }, `${score.today_points} pt`)),
      h('div', {}, h('dt', {}, 'Is hafte'), h('dd', { class: 'num' }, `${score.week_points} / ${score.week_max_points}`)),
      h('div', {}, h('dt', {}, 'Lagataar'), h('dd', { class: 'num' }, `${days} din`)),
    ),
    h('ul', { class: 'score-missions' }, score.today.map((mission) => h('li', {},
      h('span', {}, mission.label),
      h('span', { class: 'pill num', dataset: { complete: Boolean(mission.points) } },
        mission.points ? `+${mission.points} pt` : `${mission.progress} / ${mission.target}`),
    ))),
  );
}

registerCard('score.summary', summary);

registerPanel({
  id: 'dukaan-score', slot: 'home', order: 65,
  render: (state) => {
    const score = state.features?.score;
    return h('section', { class: 'card', hidden: !score },
      h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, 'Dukaan Score')),
      score ? summary(score) : null,
    );
  },
});
