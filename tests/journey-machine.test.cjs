const test = require('node:test');
const assert = require('node:assert');
const Journey = require('../.opencode/dashboard/journey-machine.js');

function memoryStorage() {
  const m = new Map();
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => m.set(k, String(v)),
    removeItem: (k) => m.delete(k),
  };
}

test('exposes all 5 guided flows with ordered tabs', () => {
  const ids = Object.keys(Journey.FLOWS);
  assert.deepStrictEqual(ids, [
    'offer_from_map',
    'offer_from_list',
    'hidden_market',
    'linkedin_share',
    'onboarding',
  ]);
  assert.strictEqual(Journey.FLOWS.offer_from_map.steps[0].viewMode, 'map');
  assert.strictEqual(Journey.FLOWS.offer_from_list.steps[0].viewMode, 'list');
});

test('walks step-by-step forward/back and persists shared context', () => {
  const store = memoryStorage();
  const eng = Journey.createEngine(store);
  assert.strictEqual(eng.getState(), null);

  let st = eng.startJourney('offer_from_map', {
    offer: { key: 'k1', title: 'AI Engineer', company: 'Glovo' },
  }, 1);
  assert.strictEqual(st.step.id, 'keyword_gap');
  assert.strictEqual(st.step.tab, 'rail-gap');
  assert.strictEqual(st.canPrev, true);

  eng.patchContext({ confirmedSkills: ['Docker'], pdfRelpath: 'cv/main_glovo.pdf' });
  st = eng.nextStep();
  assert.strictEqual(st.step.id, 'cv_studio');
  assert.strictEqual(st.context.pdfRelpath, 'cv/main_glovo.pdf');

  st = eng.nextStep();
  assert.strictEqual(st.step.id, 'apply_prep');
  assert.strictEqual(st.step.tab, 'rail-apply');

  // Rehydrate in a fresh engine instance backed by the same storage
  const eng2 = Journey.createEngine(store);
  const restored = eng2.getState();
  assert.strictEqual(restored.flowId, 'offer_from_map');
  assert.strictEqual(restored.step.id, 'apply_prep');
  assert.deepStrictEqual(restored.context.confirmedSkills, ['Docker']);

  eng2.prevStep();
  assert.strictEqual(eng2.getState().step.id, 'cv_studio');

  eng2.abandonJourney();
  assert.strictEqual(eng2.getState(), null);
});
