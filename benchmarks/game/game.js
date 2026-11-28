'use strict';

const HALF_X = 8;
const HALF_Z = 5.5;
const RADIUS = 0.34;
const SPEED = 5.8;
const STEP = 1 / 120;
const MAX_DELTA = 1 / 15;

const arena = {
  spawn: { x: 0, z: -4.6 },
  blocks: [
    { x: -4, z: -2, w: 3.1, d: 1.2, h: 1.05 },
    { x: 3.6, z: -2.3, w: 1.25, d: 2.55, h: 1.5 },
    { x: -.5, z: .15, w: 2.45, d: 1.75, h: 1.4 },
    { x: -4.1, z: 2.1, w: 1.3, d: 2.05, h: 1.4 },
    { x: 3.7, z: 2.5, w: 2.5, d: 1.15, h: 1.15 },
    { x: -.1, z: 3.8, w: 1.8, d: .7, h: .8 },
  ],
  signals: [
    [-6.6, -4.1], [-6.4, .3], [-5.6, 4.3], [-2.5, 3.6],
    [2.3, 4.45], [6.55, 3.7], [6.3, -3.5], [1.65, -1.25],
  ].map(([x, z]) => ({ x, z })),
  patrols: [
    { x: -3, z: -.2, dx: 0, dz: 2.8, speed: 1.35, phase: .3 },
    { x: 4.65, z: -.45, dx: 2.05, dz: 0, speed: 1.65, phase: 1.85 },
    { x: 0, z: -3.2, dx: 2.5, dz: 0, speed: 1.15, phase: 2.55 },
  ],
};

const clamp = (value, minimum, maximum) => Math.max(minimum, Math.min(maximum, value));

function reset(scene = arena) {
  return {
    scene,
    player: { ...scene.spawn },
    signals: scene.signals.map(signal => ({ ...signal, collected: false })),
    drones: scene.patrols.map(patrol => dronePosition(patrol, 0)),
    score: 0,
    time: 0,
    phase: 'ready',
  };
}

function dronePosition(patrol, time) {
  const offset = Math.sin(time * patrol.speed + patrol.phase);
  return { x: patrol.x + patrol.dx * offset, z: patrol.z + patrol.dz * offset };
}

function blocked(blocks, x, z) {
  if (Math.abs(x) > HALF_X - RADIUS || Math.abs(z) > HALF_Z - RADIUS) return true;
  return blocks.some(block => Math.hypot(
    Math.max(0, Math.abs(x - block.x) - block.w / 2),
    Math.max(0, Math.abs(z - block.z) - block.d / 2),
  ) < RADIUS);
}

function tick(state, input, dt) {
  state.time += dt;
  const { player, scene } = state;
  const x = Number(Boolean(input.right)) - Number(Boolean(input.left));
  const z = Number(Boolean(input.up)) - Number(Boolean(input.down));
  const distance = SPEED * dt / (Math.hypot(x, z) || 1);
  const nextX = player.x + x * distance;
  const nextZ = player.z + z * distance;
  if (x && !blocked(scene.blocks, nextX, player.z)) player.x = nextX;
  if (z && !blocked(scene.blocks, player.x, nextZ)) player.z = nextZ;

  for (let i = 0; i < scene.patrols.length; i++) {
    const drone = dronePosition(scene.patrols[i], state.time);
    state.drones[i] = drone;
    if (Math.hypot(player.x - drone.x, player.z - drone.z) < RADIUS + .48) {
      state.phase = 'lost';
    }
  }
  if (state.phase === 'lost') return;

  for (const signal of state.signals) {
    if (!signal.collected && Math.hypot(signal.x - player.x, signal.z - player.z) < .62) {
      signal.collected = true;
      state.score++;
    }
  }
  if (state.score === state.signals.length) state.phase = 'won';
}

function update(state, input, elapsed) {
  const duration = Number.isFinite(elapsed) ? clamp(elapsed, 0, MAX_DELTA) : 0;
  const count = Math.ceil(duration / STEP);
  for (let i = 0; i < count && state.phase === 'running'; i++) {
    tick(state, input, duration / count);
  }
}

function cameraFor(width, height) {
  return { width, height, focal: Math.min(width * .88, height * 1.42) };
}

function project(camera, x, y, z) {
  const dy = y - 11;
  const dz = z + 16;
  const depth = .82 * dz - .57236352085 * dy;
  const scale = camera.focal / depth;
  return {
    x: camera.width / 2 + x * scale,
    y: camera.height * .53 - (.82 * dy + .57236352085 * dz) * scale,
    depth,
  };
}

const facePoints = [
  [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5],
  [2, 3, 7, 6], [3, 0, 4, 7],
];
const colors = {
  block: ['#7669b2', '#514681', '#42365d', '#3f375d', '#584b90'],
  signal: ['#fff0a8', '#edaf4e', '#b36e33', '#dda644', '#f3bb5d'],
  runner: ['#adfff0', '#3ed4cb', '#218d94', '#276d89', '#329ea0'],
  drone: ['#ff8a9c', '#d94268', '#a02b54', '#832b55', '#bf3e68'],
  rail: ['#33496d', '#283756', '#20304d', '#283756', '#283756'],
};

function box(camera, faces, { x, z, w, d, h, y = 0, angle = 0, color }) {
  const cos = Math.cos(angle);
  const sin = Math.sin(angle);
  const corners = [[-w, -d], [w, -d], [w, d], [-w, d]];
  const vertices = Array.from({ length: 8 }, (_, i) => {
    const [a, b] = corners[i % 4];
    return project(camera, x + (a * cos - b * sin) / 2, y + (i >= 4 ? h : 0),
      z + (a * sin + b * cos) / 2);
  });
  facePoints.forEach((indices, i) => {
    const points = indices.map(index => vertices[index]);
    const [a, b, c] = points;
    const winding = (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x);
    if (winding < 0) {
      faces.push({
        points,
        fill: colors[color][i],
        depth: points.reduce((sum, point) => sum + point.depth, 0) / points.length,
      });
    }
  });
}

function runBrowser() {
  const get = id => document.getElementById(id);
  const canvas = get('arena');
  const ctx = canvas.getContext('2d');
  const overlay = get('overlay');
  const startButton = get('start');
  const restartButton = get('restart');
  const score = get('score');
  const time = get('time');
  const stage = canvas.parentElement;
  const keys = new Set();
  const pointers = new Map();
  const inputMap = {
    w: 'up', a: 'left', s: 'down', d: 'right',
    arrowup: 'up', arrowleft: 'left', arrowdown: 'down', arrowright: 'right',
  };
  let state = reset();
  let camera;
  let grid;
  let previous = 0;

  function resize() {
    const { width, height } = canvas.getBoundingClientRect();
    const ratio = Math.min(devicePixelRatio || 1, 2);
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    camera = cameraFor(width, height);
    grid = new Path2D();
    for (let x = -HALF_X; x <= HALF_X; x++) addGridLine(x, -HALF_Z, x, HALF_Z);
    for (let z = -HALF_Z; z <= HALF_Z; z++) addGridLine(-HALF_X, z, HALF_X, z);
  }

  function addGridLine(x1, z1, x2, z2) {
    const from = floorPoint(x1, z1);
    const to = floorPoint(x2, z2);
    grid.moveTo(from.x, from.y);
    grid.lineTo(to.x, to.y);
  }

  function paint(points, fill, edge) {
    ctx.beginPath();
    ctx.moveTo(points[0].x, points[0].y);
    for (const point of points.slice(1)) ctx.lineTo(point.x, point.y);
    ctx.closePath();
    ctx.fillStyle = fill;
    ctx.fill();
    if (edge) {
      ctx.strokeStyle = edge;
      ctx.stroke();
    }
  }

  function floorPoint(x, z) {
    return project(camera, x, 0, z);
  }

  function draw(now) {
    const { width, height } = camera;
    const background = ctx.createLinearGradient(0, 0, 0, height);
    background.addColorStop(0, '#111f38');
    background.addColorStop(1, '#070b15');
    ctx.fillStyle = background;
    ctx.fillRect(0, 0, width, height);
    paint([floorPoint(-HALF_X, -HALF_Z), floorPoint(HALF_X, -HALF_Z),
      floorPoint(HALF_X, HALF_Z), floorPoint(-HALF_X, HALF_Z)], '#14243a');
    ctx.strokeStyle = '#263c59';
    ctx.stroke(grid);

    const faces = [];
    for (const z of [-HALF_Z, HALF_Z]) box(camera, faces, { x: 0, z, w: 16,
      d: .13, h: .12, color: 'rail' });
    for (const x of [-HALF_X, HALF_X]) box(camera, faces, { x, z: 0, w: .13,
      d: 11, h: .12, color: 'rail' });
    for (const block of state.scene.blocks) box(camera, faces, { ...block, color: 'block' });
    const spin = now / 740;
    for (const signal of state.signals) {
      if (signal.collected) continue;
      box(camera, faces, { ...signal, w: .4, d: .4, h: .48, angle: spin,
        y: .25 + .1 * Math.sin(spin * 2 + signal.x), color: 'signal' });
    }
    for (const drone of state.drones) box(camera, faces, { ...drone, w: .78, d: .78,
      h: .49, y: .15, angle: Math.PI / 4, color: 'drone' });
    box(camera, faces, { ...state.player, w: .66, d: .66, h: .67, color: 'runner' });
    faces.sort((a, b) => b.depth - a.depth);
    for (const face of faces) paint(face.points, face.fill, '#d0e6ff26');
  }

  function showResult() {
    const won = state.phase === 'won';
    get('panel-title').textContent = won ? 'All signals recovered' : 'Drone contact';
    get('panel-copy').textContent = won ? 'Run complete in ' + state.time.toFixed(1) + 's.'
      : 'Signals recovered ' + state.score + ' / ' + state.signals.length + '.';
    startButton.textContent = 'Run again';
    overlay.hidden = false;
    startButton.focus({ preventScroll: true });
  }

  function start() {
    state = reset();
    state.phase = 'running';
    overlay.hidden = true;
    if (document.activeElement === startButton) startButton.blur();
  }

  function frame(now) {
    if (state.phase === 'running') {
      const input = {};
      for (const key of keys) input[inputMap[key]] = true;
      for (const { direction } of pointers.values()) input[direction] = true;
      update(state, input, (now - previous) / 1000);
      if (state.phase !== 'running') showResult();
    }
    score.textContent = state.score + ' / ' + state.signals.length;
    time.textContent = state.time.toFixed(1) + 's';
    draw(now);
    previous = now;
    requestAnimationFrame(frame);
  }

  startButton.addEventListener('click', start);
  restartButton.addEventListener('click', start);
  window.addEventListener('keydown', event => {
    const key = event.key.toLowerCase();
    if (key === 'r' && !event.repeat && !event.altKey && !event.ctrlKey && !event.metaKey) start();
    if (Object.hasOwn(inputMap, key)) {
      event.preventDefault();
      keys.add(key);
    }
  });
  window.addEventListener('keyup', event => keys.delete(event.key.toLowerCase()));
  window.addEventListener('blur', () => {
    keys.clear();
    for (const { button } of pointers.values()) button.classList.remove('active');
    pointers.clear();
  });
  for (const button of document.querySelectorAll('[data-direction]')) {
    button.addEventListener('pointerdown', event => {
      event.preventDefault();
      button.setPointerCapture(event.pointerId);
      button.classList.add('active');
      pointers.set(event.pointerId, { direction: button.dataset.direction, button });
    });
    for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) {
      button.addEventListener(type, event => {
        pointers.delete(event.pointerId);
        if (![...pointers.values()].some(pointer => pointer.button === button)) {
          button.classList.remove('active');
        }
      });
    }
  }

  resize();
  new ResizeObserver(resize).observe(stage);
  requestAnimationFrame(frame);
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = { arena, reset, update, cameraFor, project, box };
} else {
  runBrowser();
}
