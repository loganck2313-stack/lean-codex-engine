'use strict';

const assert = require('node:assert/strict');
const { performance } = require('node:perf_hooks');
const { arena, reset, update, cameraFor, project, box } = require('./game.js');

function running(scene) {
  const state = reset(scene);
  state.phase = 'running';
  return state;
}

function walk(state, input, steps) {
  for (let i = 0; i < steps; i++) update(state, input, 1 / 120);
}

const fixture = {
  spawn: { x: 0, z: 0 },
  blocks: [{ x: 1.5, z: 0, w: 1, d: 2 }],
  signals: [{ x: -1.3, z: 0 }, { x: -2.4, z: 0 }],
  patrols: [],
};

const blocked = running(fixture);
walk(blocked, { right: true }, 100);
assert.ok(blocked.player.x > .6 && blocked.player.x <= .66, 'runner stops at the block');
walk(blocked, { down: true }, 200);
assert.ok(blocked.player.z > -5.16 && blocked.player.z < -5.1, 'runner stops at arena edge');

const won = running(fixture);
walk(won, { left: true }, 20);
assert.equal(won.score, 1);
walk(won, {}, 10);
assert.equal(won.score, 1, 'collected signal cannot be counted twice');
walk(won, { left: true }, 30);
assert.equal(won.phase, 'won');
assert.equal(won.score, 2);
const completedTime = won.time;
walk(won, { right: true }, 20);
assert.equal(won.time, completedTime);

const patrol = { x: .6, z: 0, dx: 0, dz: 0, speed: 1, phase: 0 };
const lost = running({ ...fixture, patrols: [patrol] });
update(lost, {}, 1 / 120);
assert.equal(lost.phase, 'lost');

const restarted = reset(won.scene);
assert.equal(restarted.phase, 'ready');
assert.equal(restarted.time, 0);
assert.equal(restarted.score, 0);
assert.deepEqual(restarted.player, fixture.spawn);
assert.ok(restarted.signals.every(signal => !signal.collected));

const capped = running(fixture);
update(capped, { left: true, down: true }, 1000);
assert.ok(Math.abs(capped.time - 1 / 15) < 1e-12, 'elapsed time is capped');
assert.ok(Math.abs(Math.hypot(capped.player.x, capped.player.z) - 5.8 / 15) < 1e-12,
  'diagonal movement retains cardinal speed');
update(capped, { right: true }, Infinity);
assert.ok(Math.abs(capped.time - 1 / 15) < 1e-12, 'invalid elapsed time is ignored');

for (const [width, height] of [[320, 265], [1024, 500]]) {
  const camera = cameraFor(width, height);
  for (const x of [-8, 8]) {
    const near = project(camera, x, 0, -5.5);
    const far = project(camera, x, 0, 5.5);
    assert.ok(near.depth > 0 && far.depth > near.depth);
    assert.ok(Math.abs(near.x - width / 2) > Math.abs(far.x - width / 2));
    for (const point of [near, far]) {
      assert.ok(point.x > 0 && point.x < width && point.y > 0 && point.y < height);
    }
  }
  const faces = [];
  box(camera, faces, { ...arena.blocks[0], color: 'block' });
  assert.equal(faces.length, 3);
  assert.equal(faces[1].fill, '#514681', 'front face remains visible');
  assert.ok(faces.flatMap(face => face.points).every(point =>
    [point.x, point.y, point.depth].every(Number.isFinite)));
}

const scene = {
  spawn: { x: 0, z: -4 },
  blocks: Array.from({ length: 384 }, (_, i) => ({
    x: i % 24 / 2 - 6, z: Math.floor(i / 24) / 3 - 1, w: .18, d: .18,
  })),
  signals: Array.from({ length: 128 }, (_, i) => ({
    x: i % 16 / 2 - 4, z: i / 48 + 1,
  })),
  patrols: Array.from({ length: 96 }, (_, i) => ({
    x: i % 12 - 5.5, z: 2 + i / 48, dx: .2, dz: .05, speed: 1 + i / 50, phase: i,
  })),
};
const load = running(scene);
const before = performance.now();
const left = { left: true };
const right = { right: true };
for (let step = 0; step < 10_000; step++) {
  update(load, Math.floor(step / 50) % 2 ? right : left, 1 / 120);
}
const elapsed = performance.now() - before;
assert.equal(load.phase, 'running');
assert.equal(load.score, 0);
assert.ok(Math.abs(load.player.x) < 1e-9);
assert.ok(Math.abs(load.time - 10_000 / 120) < 1e-8);

console.log('PASS movement, collisions, pickups, win/loss, restart, timestep, and perspective');
console.log('PASS 10,000 updates with 384 blocks, 128 signals, and 96 drones in ' +
  elapsed.toFixed(1) + ' ms of wall-clock time (simulation only)');
