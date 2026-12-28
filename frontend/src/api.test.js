import test from 'node:test';
import assert from 'node:assert/strict';

import { getJobStatus, readyCheck, submitAnalysisJob } from './api.js';

test('readyCheck returns mock ready status', async () => {
  const result = await readyCheck();
  assert.equal(result.status, 'ready');
  assert.ok(Array.isArray(result.models));
});

test('submitAnalysisJob accepts a valid mock payload', async () => {
  const result = await submitAnalysisJob({
    query: 'What changed between these two dates?',
    files: [new File(['demo'], 't1.png', { type: 'image/png' })],
  });
  assert.equal(result.status, 'accepted');
  assert.match(result.job_id, /^job_/);
});

test('getJobStatus returns a completed response with task data', async () => {
  const result = await getJobStatus('job_0001');
  assert.equal(result.status, 'completed');
  assert.equal(result.result.task, 'change_vqa');
  assert.ok(Array.isArray(result.result.evidence));
});
