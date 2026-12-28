import test from 'node:test';
import assert from 'node:assert/strict';

import { DEMOS, getDemo } from './demoConfig.js';

test('demo catalog contains four real local missions', () => {
  assert.deepEqual(Object.keys(DEMOS), ['urban', 'change', 'sar', 'vegetation']);
  for (const demo of Object.values(DEMOS)) {
    assert.ok(demo.query.length > 0);
    assert.ok(demo.files.length > 0);
    assert.equal(demo.files.length, demo.metadata.length);
  }
});

test('demo metadata preserves modality and published date provenance', () => {
  assert.equal(getDemo('sar').metadata[1].modality, 'sar');
  assert.equal(getDemo('sar').metadata[0].acquisition_time, '2018-05-02T00:00:00Z');
  assert.equal(getDemo('missing'), null);
  assert.equal(getDemo('change').metadata[1].acquisition_time, '2026-08-30T00:00:00Z');
});