import test from 'node:test';
import assert from 'node:assert/strict';

import { createMockState, setErrorState, setLowConfidenceState, setReportState } from './state.js';

test('state tracks low-confidence and error conditions', () => {
  const state = createMockState();
  setLowConfidenceState(state, true);
  setErrorState(state, 'File format unsupported.');

  assert.equal(state.lowConfidence, true);
  assert.equal(state.error, 'File format unsupported.');
});

test('state can store a generated report', () => {
  const state = createMockState();
  setReportState(state, { query: 'What changed?', answer: 'Changed area detected.' });

  assert.equal(state.report.answer, 'Changed area detected.');
});
