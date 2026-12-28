import test from 'node:test';
import assert from 'node:assert/strict';

import { buildViewerCards, resolveViewMode } from './viewerUtils.js';

test('resolveViewMode classifies change tasks as bi-temporal', () => {
  assert.equal(resolveViewMode('change_vqa'), 'bi-temporal');
});

test('resolveViewMode classifies optical-sar tasks as multimodal', () => {
  assert.equal(resolveViewMode('optical_sar_analysis'), 'multimodal');
});

test('buildViewerCards includes mode-specific labels', () => {
  const html = buildViewerCards('change_vqa');
  assert.match(html, /T1/);
  assert.match(html, /T2/);
});
