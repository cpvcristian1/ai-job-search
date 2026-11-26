const test = require('node:test');
const assert = require('node:assert');
const MobileConfig = require('../.opencode/dashboard/mobile-config.js');

test('normalizeServerUrl handles https and strips trailing slash', () => {
  assert.strictEqual(
    MobileConfig.normalizeServerUrl('https://my-pc.tailnet.ts.net/'),
    'https://my-pc.tailnet.ts.net'
  );
  assert.strictEqual(
    MobileConfig.normalizeServerUrl('my-pc.tailnet.ts.net'),
    'https://my-pc.tailnet.ts.net'
  );
});

test('normalizeServerUrl allows local development over http', () => {
  assert.strictEqual(
    MobileConfig.normalizeServerUrl('http://127.0.0.1:8931/'),
    'http://127.0.0.1:8931'
  );
  assert.strictEqual(
    MobileConfig.normalizeServerUrl('http://localhost:8931'),
    'http://localhost:8931'
  );
  assert.strictEqual(
    MobileConfig.normalizeServerUrl('http://192.168.1.137:8931/'),
    'http://192.168.1.137:8931'
  );
});

test('normalizeServerUrl rejects plain http for remote addresses', () => {
  assert.throws(() => {
    MobileConfig.normalizeServerUrl('http://my-pc.tailnet.ts.net:8931');
  }, /Solo se permiten conexiones HTTPS/);
});

test('apiUrl builds paths correctly', () => {
  assert.strictEqual(MobileConfig.apiUrl('', '/api/jobs'), '/api/jobs');
  assert.strictEqual(
    MobileConfig.apiUrl('https://my-pc.tailnet.ts.net', '/api/jobs'),
    'https://my-pc.tailnet.ts.net/api/jobs'
  );
});

test('shouldPromptForServer logic', () => {
  assert.strictEqual(MobileConfig.shouldPromptForServer(true, ''), true);
  assert.strictEqual(MobileConfig.shouldPromptForServer(true, 'https://my-pc.ts.net'), false);
  assert.strictEqual(MobileConfig.shouldPromptForServer(false, ''), false);
  assert.strictEqual(MobileConfig.extractSharedLinkedInUrl('Mira https://es.linkedin.com/jobs/view/ai-engineer-123456789?trk=abc'), 'https://www.linkedin.com/jobs/view/123456789');
});
