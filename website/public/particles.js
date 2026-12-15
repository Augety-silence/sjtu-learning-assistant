/* 纸上的墨流：首尾共享一个时钟，曲线、点云和留痕来自同一束纤维。 */
(function () {
  'use strict';

  if (window.__SJTU_PARTICLES__ && typeof window.__SJTU_PARTICLES__.cleanup === 'function') {
    window.__SJTU_PARTICLES__.cleanup();
  }
  var fields = [], waves = [], listeners = [], raf = null, lastTime = 0, frames = 0;
  var enabled = true, mode = 'flow', density = 1, closed = false, initialized = false, suspended = false;
  var supported = true, interactionCount = 0, drawMilliseconds = 0, drawSamples = [];
  var startupObserver = null, startupTimer = null, intersectionObserver = null, resizeObserver = null;
  var liveHost = null, liveObserver = null;
  var media = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };
  var reducedMotion = !!media.matches;
  var MAX_PARTICLES = 880, MAX_WAVES = 8, STRIDE = 10, POINTS = 20;
  var style = null, headerHeight = 0;
  var colors = ['rgba(23,23,23,.64)', 'rgba(65,65,65,.52)', 'rgba(115,115,115,.46)', 'rgba(255,255,255,.78)'];
  var lineColors = ['rgba(23,23,23,.29)', 'rgba(70,70,70,.23)', 'rgba(115,115,115,.17)', 'rgba(115,115,115,.17)'];
  var ALPHA_STEPS = 7, FLOW_CELL = 16;

  function on(target, event, handler, options) {
    target.addEventListener(event, handler, options);
    listeners.push(function () { target.removeEventListener(event, handler, options); });
  }
  function clamp(value, low, high) { return Math.max(low, Math.min(high, value)); }
  function random(value) { var n = Math.sin(value * 127.1 + 311.7) * 43758.5453; return n - Math.floor(n); }
  function visibleFields() {
    // 模块预览显示时，页眉边缘残留的微小交集不代表首尾正在使用。
    if (liveHost && !liveHost.hidden) return [];
    return fields.filter(function (field) { return field.visible && field.width > 0 && field.height > 0; });
  }
  function average() { return drawSamples.length ? drawSamples.reduce(function (sum, value) { return sum + value; }, 0) / drawSamples.length : 0; }
  function percentile() {
    if (!drawSamples.length) return 0;
    var sorted = drawSamples.slice().sort(function (a, b) { return a - b; });
    return sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.95))];
  }
  function snapshot() {
    var visible = visibleFields();
    return {
      running: raf !== null, enabled: enabled, mode: mode, density: density,
      count: fields.reduce(function (sum, field) { return sum + field.count; }, 0), maxParticles: MAX_PARTICLES,
      allocatedCount: fields.reduce(function (sum, field) { return sum + field.count; }, 0),
      activeCount: visible.reduce(function (sum, field) { return sum + field.count; }, 0),
      fibers: fields.reduce(function (sum, field) { return sum + field.fibers; }, 0),
      frames: frames, visible: visible.length > 0, visiblePages: visible.map(function (field) { return field.host.id || field.name; }),
      loops: raf === null ? 0 : 1, activeRaf: raf === null ? 0 : 1,
      drawMilliseconds: drawMilliseconds, avgDrawMilliseconds: average(), p95DrawMilliseconds: percentile(),
      drawSamples: drawSamples.slice(), interactionCount: interactionCount, canvasCount: fields.length,
      waves: waves.length, reducedMotion: reducedMotion, supported: supported, ready: initialized,
      closed: closed, suspended: suspended, headerHeight: headerHeight
    };
  }
  function updateControls() {
    fields.forEach(function (field) {
      field.toggle.setAttribute('aria-pressed', String(!enabled));
      field.toggle.textContent = supported ? (enabled ? '暂停动效' : '继续动效') : '动效暂不可用';
      field.toggle.disabled = !supported;
      field.toggle.setAttribute('aria-label', enabled ? '暂停动效' : '继续动效');
      field.canvas.hidden = !supported;
    });
  }
  function stop() {
    if (raf !== null) window.cancelAnimationFrame(raf);
    raf = null; lastTime = 0;
  }
  function schedule() {
    if (closed || suspended || !supported || !initialized || !enabled || reducedMotion || document.hidden || !visibleFields().length) {
      stop(); return;
    }
    if (raf === null) raf = window.requestAnimationFrame(tick);
  }
  function drawStatic() {
    if (closed || suspended || !supported || document.hidden) return;
    visibleFields().forEach(function (field) { draw(field, field.elapsed, false, 0); });
  }
  function refresh() {
    updateControls();
    if (reducedMotion || !enabled) drawStatic();
    schedule();
  }
  function setEnabled(value) {
    if (closed) return false;
    enabled = !!value;
    if (!enabled) { stop(); waves.length = 0; clearPointers(); }
    refresh(); return snapshot();
  }
  // 仅供自动验收使用；页面没有模式或强度设置。
  function setMode(value) {
    if (closed || ['flow', 'magnet', 'network'].indexOf(value) === -1) return false;
    mode = value; refresh(); return snapshot();
  }
  function setDensity(value) {
    if (closed) return false;
    var next = Number(value);
    if (!Number.isFinite(next)) return false;
    density = clamp(next > 1 ? next / MAX_PARTICLES : next, 0.2, 1);
    fields.forEach(seed); refresh(); return snapshot();
  }
  function bezier(a, b, c, d, t) {
    var u = 1 - t;
    return u * u * u * a + 3 * u * u * t * b + 3 * u * t * t * c + t * t * t * d;
  }
  function tangent(a, b, c, d, t) {
    var u = 1 - t;
    return 3 * u * u * (b - a) + 6 * u * t * (c - b) + 3 * t * t * (d - c);
  }
  function smooth(low, high, value) {
    var t = clamp((value - low) / Math.max(1, high - low), 0, 1);
    return t * t * (3 - 2 * t);
  }
  function buildAvoidance(field) {
    var columns = Math.max(2, Math.ceil(field.width / FLOW_CELL) + 1), rows = Math.max(2, Math.ceil(field.height / FLOW_CELL) + 1);
    var size = columns * rows;
    field.flow = { columns: columns, rows: rows, x: new Float32Array(size), y: new Float32Array(size), alpha: new Float32Array(size) };
    field.sample = new Float32Array(3);
    field.flow.alpha.fill(1);
    var strengths = new Float32Array(size);
    var fadeStart = Math.max(field.layoutBox.bottom + 12, field.height - 122), fadeEnd = Math.max(fadeStart + 24, field.height - 8);
    // 每个字行只写入自己的有限影响范围，测量时也避免扫描整页 × 全部文字。
    for (var k = 0; k < field.obstacles.length; k++) {
      var obstacle = field.obstacles[k], reach = obstacle.halo + 42;
      var left = clamp(Math.floor((obstacle.cx - obstacle.hx - reach) / FLOW_CELL), 0, columns - 1);
      var right = clamp(Math.ceil((obstacle.cx + obstacle.hx + reach) / FLOW_CELL), 0, columns - 1);
      var top = clamp(Math.floor((obstacle.cy - obstacle.hy - reach) / FLOW_CELL), 0, rows - 1);
      var bottom = clamp(Math.ceil((obstacle.cy + obstacle.hy + reach) / FLOW_CELL), 0, rows - 1);
      for (var row = top; row <= bottom; row++) {
        for (var column = left; column <= right; column++) {
          var index = row * columns + column, dx = column * FLOW_CELL - obstacle.cx, dy = row * FLOW_CELL - obstacle.cy;
          var qx = Math.abs(dx) - obstacle.hx + obstacle.radius, qy = Math.abs(dy) - obstacle.hy + obstacle.radius;
          var ox = Math.max(0, qx), oy = Math.max(0, qy), outside = Math.hypot(ox, oy);
          var distance = outside + Math.min(Math.max(qx, qy), 0) - obstacle.radius;
          if (distance >= reach) continue;
          field.flow.alpha[index] = Math.min(field.flow.alpha[index], smooth(2, obstacle.halo, distance));
          var influence = 1 - smooth(0, reach, distance);
          if (influence <= strengths[index]) continue;
          strengths[index] = influence;
          var nx = 0, ny = 0;
          if (outside > .001) { nx = ox / outside * (dx < 0 ? -1 : 1); ny = oy / outside * (dy < 0 ? -1 : 1); }
          else if (qx > qy) nx = dx < 0 ? -1 : 1;
          else ny = dy < 0 ? -1 : 1;
          var displacement = Math.min(96, Math.max(0, -distance) + obstacle.halo * .72) * influence;
          field.flow.x[index] = nx * displacement; field.flow.y[index] = ny * displacement;
        }
      }
    }
    for (var r = 0; r < rows; r++) {
      var y = r * FLOW_CELL, edge = smooth(0, 18, y) * (1 - smooth(fadeStart, fadeEnd, y));
      for (var c = 0; c < columns; c++) field.flow.alpha[r * columns + c] *= edge;
    }
  }
  function sampleFlow(field, x, y) {
    var flow = field.flow, gx = clamp(x / FLOW_CELL, 0, flow.columns - 1.001), gy = clamp(y / FLOW_CELL, 0, flow.rows - 1.001);
    var column = Math.floor(gx), row = Math.floor(gy), tx = gx - column, ty = gy - row;
    var a = row * flow.columns + column, b = a + 1, c = a + flow.columns, d = c + 1;
    var aa = (1 - tx) * (1 - ty), bb = tx * (1 - ty), cc = (1 - tx) * ty, dd = tx * ty;
    field.sample[0] = flow.x[a] * aa + flow.x[b] * bb + flow.x[c] * cc + flow.x[d] * dd;
    field.sample[1] = flow.y[a] * aa + flow.y[b] * bb + flow.y[c] * cc + flow.y[d] * dd;
    field.sample[2] = flow.alpha[a] * aa + flow.alpha[b] * bb + flow.alpha[c] * cc + flow.alpha[d] * dd;
    return field.sample[2];
  }
  function seed(field) {
    var mobile = field.width < 760;
    field.fibers = Math.max(4, Math.round((mobile ? 15 : 22) * density));
    field.count = field.fibers * POINTS;
    field.nodes = new Float32Array(field.count * STRIDE);
    field.particleBins = new Uint8Array(field.count); field.segmentBins = new Uint8Array(field.count);
    field.particleNext = new Int16Array(field.count); field.segmentNext = new Int16Array(field.count);
    field.particleHeads = new Int16Array(colors.length * ALPHA_STEPS); field.segmentHeads = new Int16Array(colors.length * ALPHA_STEPS);
    field.segments = new Float32Array(field.count * 6);
    var copy = field.copyBox, channels = field.channelsBox, layout = field.layoutBox;
    var gap = mobile ? field.width - 15 : (copy.right + channels.left) / 2;
    var top = Math.max(27, layout.top - 64), bottom = Math.min(field.height - 35, Math.max(layout.bottom + 24, (layout.bottom + field.bottomBox.top) / 2));
    var middle = (top + bottom) / 2, w = field.width;
    var first = [-w * .045, top + 38, w * .21, top - 49, gap - w * .06, top - 48, gap, middle];
    var second = [gap, middle, gap + w * .035, bottom - 8, w * .77, bottom + 28, w * 1.045, bottom - 4];
    if (mobile) {
      first = [-24, 21, w * .38, -8, w - 4, 5, gap, middle];
      second = [gap, middle, w + 17, bottom - 35, w * .6, bottom + 8, -24, bottom + 20];
    }
    for (var line = 0; line < field.fibers; line++) {
      var spread = (line / Math.max(1, field.fibers - 1) - .5) * (mobile ? 55 : 102);
      for (var point = 0; point < POINTS; point++) {
        var index = line * POINTS + point, offset = index * STRIDE;
        var u = clamp((point + .14 * Math.sin(line * .8)) / (POINTS - 1), 0, 1);
        var t = u < .5 ? u * 2 : (u - .5) * 2, curve = u < .5 ? first : second;
        var x = bezier(curve[0], curve[2], curve[4], curve[6], t);
        var y = bezier(curve[1], curve[3], curve[5], curve[7], t);
        var tx = tangent(curve[0], curve[2], curve[4], curve[6], t);
        var ty = tangent(curve[1], curve[3], curve[5], curve[7], t), length = Math.hypot(tx, ty) || 1;
        var ribbon = spread * (.48 + .52 * Math.sin(Math.PI * u)) + Math.sin(u * 15 + line * .7) * 4;
        x += -ty / length * ribbon; y += tx / length * ribbon;
        // 先把纤维的静态家位置梳到字行与按钮周围，透明度只负责收尾。
        for (var pass = 0; pass < 2; pass++) {
          sampleFlow(field, x, y);
          x += field.sample[0] * (pass ? .55 : .85); y += field.sample[1] * (pass ? .55 : .85);
        }
        field.nodes[offset] = field.nodes[offset + 4] = x;
        field.nodes[offset + 1] = field.nodes[offset + 5] = y;
        field.nodes[offset + 6] = u;
        field.nodes[offset + 7] = random(index + field.index * 200) * Math.PI * 2;
        field.nodes[offset + 8] = .55 + random(index * 3 + 8) * 1.15;
        field.nodes[offset + 9] = line % 4;
      }
    }
    field.painted = false;
  }
  function measure(field) {
    if (closed) return;
    var box = field.host.getBoundingClientRect();
    field.width = Math.max(0, box.width); field.height = Math.max(0, box.height);
    field.pageLeft = box.left + window.scrollX; field.pageTop = box.top + window.scrollY;
    var ratio = Math.min(2, window.devicePixelRatio || 1);
    field.canvas.width = Math.round(field.width * ratio); field.canvas.height = Math.round(field.height * ratio);
    if (field.ctx) field.ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    function local(selector) {
      var element = field.host.querySelector(selector), rect = element ? element.getBoundingClientRect() : box;
      return { left: rect.left - box.left, top: rect.top - box.top, right: rect.right - box.left, bottom: rect.bottom - box.top };
    }
    field.copyBox = local('.download-copy'); field.channelsBox = local('.download-channels'); field.layoutBox = local('.download-layout'); field.bottomBox = local('.download-bottom');
    field.obstacles = [];
    function obstacleAt(bounds, control, heading) {
      if (!bounds.width || !bounds.height || field.obstacles.length >= 160) return;
      field.obstacles.push({ cx: bounds.left - box.left + bounds.width / 2, cy: bounds.top - box.top + bounds.height / 2,
        hx: bounds.width / 2 + (control ? 3 : 1), hy: bounds.height / 2 + (control ? 3 : 1),
        radius: Math.min(bounds.height / 2, control ? 12 : 16), halo: control ? 38 : heading ? 38 : 27 });
    }
    // 所有文字按真实行测量，资源区分隔线与页底空隙继续承接墨流。
    field.host.querySelectorAll('.download-copy,.download-channels,.download-bottom').forEach(function (region) {
      var walker = document.createTreeWalker(region, 4), node;
      while ((node = walker.nextNode())) {
        if (!node.textContent.trim() || node.parentElement.closest('button,.download-primary')) continue;
        var range = document.createRange(); range.selectNodeContents(node);
        var heading = !!node.parentElement.closest('h1,h2,h3');
        Array.prototype.forEach.call(range.getClientRects(), function (bounds) { obstacleAt(bounds, false, heading); });
      }
    });
    field.host.querySelectorAll('button,.download-primary').forEach(function (element) { obstacleAt(element.getBoundingClientRect(), true, false); });
    buildAvoidance(field);
    seed(field);
  }
  function readHeaderHeight() {
    var header = document.querySelector('.story-shell .story-header');
    return header ? Math.max(0, header.getBoundingClientRect().height) : 0;
  }
  function observeFields() {
    if (closed) return;
    if (intersectionObserver) intersectionObserver.disconnect();
    fields.forEach(function (field) { field.visible = false; field.pointer.active = false; });
    intersectionObserver = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        var field = fields.find(function (item) { return item.host === entry.target; });
        if (field) {
          field.visible = entry.isIntersecting && entry.intersectionRatio > 0 && entry.intersectionRect.bottom > headerHeight;
          if (!field.visible) field.pointer.active = false;
        }
      });
      refresh();
    }, { rootMargin: -headerHeight + 'px 0px 0px 0px', threshold: [0, 0.02, 0.1] });
    fields.forEach(function (field) { intersectionObserver.observe(field.host); });
  }
  function measureAll() {
    if (closed) return;
    fields.forEach(measure);
    var nextHeaderHeight = readHeaderHeight();
    if (nextHeaderHeight !== headerHeight) {
      headerHeight = nextHeaderHeight;
      if (intersectionObserver) observeFields();
    }
    if (!intersectionObserver) updateVisibility();
    refresh();
  }
  function updateVisibility() {
    fields.forEach(function (field) {
      var top = field.pageTop - window.scrollY;
      field.visible = top < window.innerHeight && top + field.height > headerHeight;
    });
    refresh();
  }
  function clearPointers() {
    fields.forEach(function (field) { field.pointer.active = false; field.pointer.vx = 0; field.pointer.vy = 0; field.pointer.dragging = false; });
  }
  function advance(field, dt, now) {
    var nodes = field.nodes, pointer = field.pointer, seconds = field.elapsed / 1000;
    var damping = Math.pow(.895, dt);
    for (var i = 0; i < field.count; i++) {
      var n = i * STRIDE, u = nodes[n + 6], phase = nodes[n + 7];
      var breath = Math.sin(seconds * .38 + u * 9 + phase * .16);
      var targetX = nodes[n + 4] + Math.cos(seconds * .25 + u * 8) * (7 + 4 * breath);
      var targetY = nodes[n + 5] + breath * (10 + 6 * Math.sin(Math.PI * u));
      var ax = (targetX - nodes[n]) * .009, ay = (targetY - nodes[n + 1]) * .009;
      sampleFlow(field, nodes[n], nodes[n + 1]);
      ax += field.sample[0] * .009; ay += field.sample[1] * .009;
      if (pointer.active) {
        var dx = pointer.x - nodes[n], dy = pointer.y - nodes[n + 1], distance = Math.hypot(dx, dy) || 1;
        var reach = pointer.dragging ? 240 : 175;
        if (distance < reach) {
          var force = (1 - distance / reach), pull = force * (pointer.dragging ? .44 : .13);
          ax += dx / distance * pull - dy / distance * force * .14 + pointer.vx * force * (pointer.dragging ? .095 : .032);
          ay += dy / distance * pull + dx / distance * force * .14 + pointer.vy * force * (pointer.dragging ? .095 : .032);
        }
      }
      for (var k = 0; k < waves.length; k++) {
        var wave = waves[k];
        if (wave.field !== field) continue;
        var wx = nodes[n] - wave.x, wy = nodes[n + 1] - wave.y, dist = Math.hypot(wx, wy) || 1;
        var age = clamp((now - wave.started) / 1500, 0, 1);
        if (dist < 260) {
          var scatter = (1 - dist / 260) * Math.pow(1 - age, 3) * .62;
          ax += wx / dist * scatter; ay += wy / dist * scatter;
        }
      }
      nodes[n + 2] = (nodes[n + 2] + ax * dt) * damping;
      nodes[n + 3] = (nodes[n + 3] + ay * dt) * damping;
      var speed = Math.hypot(nodes[n + 2], nodes[n + 3]);
      if (speed > 7) { nodes[n + 2] *= 7 / speed; nodes[n + 3] *= 7 / speed; }
      nodes[n] += nodes[n + 2] * dt; nodes[n + 1] += nodes[n + 3] * dt;
    }
    pointer.vx *= Math.pow(.88, dt); pointer.vy *= Math.pow(.88, dt);
  }
  function draw(field, now, moving, dt) {
    if (!field.ctx) return;
    var ctx = field.ctx, nodes = field.nodes;
    if (moving) { field.elapsed += dt * 16.667; advance(field, dt, now); }
    if (!moving || !field.painted) ctx.clearRect(0, 0, field.width, field.height);
    else {
      ctx.globalCompositeOperation = 'destination-out';
      ctx.fillStyle = 'rgba(0,0,0,.22)'; ctx.fillRect(0, 0, field.width, field.height);
      ctx.globalCompositeOperation = 'source-over';
    }
    // 固定七级墨色衰减，每个二次曲线片段采样首尾与中点；不擦出白色形状。
    field.particleHeads.fill(-1); field.segmentHeads.fill(-1);
    for (var i = 0; i < field.count; i++) {
      var offset = i * STRIDE, point = i % POINTS;
      field.particleBins[i] = Math.round(sampleFlow(field, nodes[offset], nodes[offset + 1]) * ALPHA_STEPS);
      var previous = point ? offset - STRIDE : offset, next = point < POINTS - 1 ? offset + STRIDE : offset;
      var sx = point ? (nodes[previous] + nodes[offset]) / 2 : nodes[offset];
      var sy = point ? (nodes[previous + 1] + nodes[offset + 1]) / 2 : nodes[offset + 1];
      var ex = point < POINTS - 1 ? (nodes[offset] + nodes[next]) / 2 : nodes[offset];
      var ey = point < POINTS - 1 ? (nodes[offset + 1] + nodes[next + 1]) / 2 : nodes[offset + 1];
      var alpha = Math.min(sampleFlow(field, sx, sy), sampleFlow(field, ex, ey), sampleFlow(field, sx * .25 + nodes[offset] * .5 + ex * .25, sy * .25 + nodes[offset + 1] * .5 + ey * .25));
      field.segmentBins[i] = Math.round(alpha * ALPHA_STEPS);
      var particleBucket = nodes[offset + 9] * ALPHA_STEPS + field.particleBins[i] - 1;
      if (field.particleBins[i]) { field.particleNext[i] = field.particleHeads[particleBucket]; field.particleHeads[particleBucket] = i; }
      var segmentBucket = nodes[offset + 9] * ALPHA_STEPS + field.segmentBins[i] - 1;
      if (field.segmentBins[i]) { field.segmentNext[i] = field.segmentHeads[segmentBucket]; field.segmentHeads[segmentBucket] = i; }
      var segmentOffset = i * 6;
      field.segments[segmentOffset] = sx; field.segments[segmentOffset + 1] = sy;
      field.segments[segmentOffset + 2] = nodes[offset]; field.segments[segmentOffset + 3] = nodes[offset + 1];
      field.segments[segmentOffset + 4] = ex; field.segments[segmentOffset + 5] = ey;
    }
    // 固定数量的绘制批次；相邻片段首尾相接，空处保留浓墨与前后层次。
    for (var shade = 0; shade < colors.length; shade++) {
      ctx.strokeStyle = lineColors[shade]; ctx.lineWidth = shade === 0 ? 1.05 : .65;
      for (var bucket = 1; bucket <= ALPHA_STEPS; bucket++) {
        var head = shade * ALPHA_STEPS + bucket - 1;
        ctx.globalAlpha = bucket / ALPHA_STEPS;
        if (field.segmentHeads[head] >= 0) {
          ctx.beginPath();
          for (var segment = field.segmentHeads[head]; segment >= 0; segment = field.segmentNext[segment]) {
            var a = segment * 6;
            ctx.moveTo(field.segments[a], field.segments[a + 1]);
            ctx.quadraticCurveTo(field.segments[a + 2], field.segments[a + 3], field.segments[a + 4], field.segments[a + 5]);
          }
          ctx.stroke();
        }
        if (field.particleHeads[head] >= 0) {
          ctx.fillStyle = colors[shade]; ctx.beginPath();
          for (var particle = field.particleHeads[head]; particle >= 0; particle = field.particleNext[particle]) {
            var n = particle * STRIDE;
            var radius = nodes[n + 8] * (shade === 3 ? .55 : 1) * (.45 + .55 * ctx.globalAlpha);
            ctx.moveTo(nodes[n] + radius, nodes[n + 1]); ctx.arc(nodes[n], nodes[n + 1], radius, 0, Math.PI * 2);
          }
          ctx.fill();
        }
      }
    }
    ctx.globalAlpha = 1;
    field.painted = true;
  }
  function tick(now) {
    raf = null;
    if (closed || suspended || !enabled || reducedMotion || document.hidden || !visibleFields().length) { stop(); return; }
    var started = performance.now(), dt = lastTime ? clamp((now - lastTime) / 16.667, 0, 2) : 1;
    lastTime = now;
    waves = waves.filter(function (wave) { return now - wave.started < 1500; });
    visibleFields().forEach(function (field) { draw(field, now, true, dt); });
    frames++; drawMilliseconds = performance.now() - started;
    drawSamples.push(drawMilliseconds); if (drawSamples.length > 120) drawSamples.shift();
    schedule();
  }
  function interactiveTarget(event) {
    return event.target.closest && event.target.closest('a,button,input,select,textarea,label,[role="button"],[contenteditable="true"],.download-copy,.download-channels,.download-bottom');
  }
  function waveAt(field, event) {
    if (!enabled || !supported || suspended || !field.visible || reducedMotion || document.hidden || interactiveTarget(event)) return;
    var x = event.pageX - field.pageLeft, y = event.pageY - field.pageTop;
    if (x < 0 || y < 0 || x > field.width || y > field.height) return;
    if (waves.length >= MAX_WAVES) waves.shift();
    waves.push({ field: field, x: x, y: y, started: performance.now() });
    for (var i = 0; i < field.count; i++) {
      var offset = i * STRIDE, dx = field.nodes[offset] - x, dy = field.nodes[offset + 1] - y;
      var distance = Math.hypot(dx, dy) || 1;
      if (distance < 280) {
        var impulse = (1 - distance / 280) * 9;
        field.nodes[offset + 2] += dx / distance * impulse;
        field.nodes[offset + 3] += dy / distance * impulse;
      }
    }
    interactionCount++; schedule();
  }
  function makeField(host, index) {
    var canvas = document.createElement('canvas'), ctx = null;
    canvas.className = 'particle-canvas ink-flow-canvas'; canvas.setAttribute('aria-hidden', 'true'); canvas.style.pointerEvents = 'none';
    try { ctx = canvas.getContext('2d', { alpha: true }); } catch (_) { /* 保留页面可用性。 */ }
    if (!ctx) supported = false;
    var toggle = document.createElement('button'); toggle.className = 'ink-motion-toggle'; toggle.type = 'button';
    var bottom = host.querySelector('.download-bottom');
    host.insertBefore(canvas, host.firstChild);
    if (bottom) bottom.appendChild(toggle); else host.appendChild(toggle);
    var field = {
      host: host, index: index, name: index ? 'download' : 'welcome', canvas: canvas, ctx: ctx, toggle: toggle,
      nodes: new Float32Array(0), count: 0, fibers: 0, visible: false, width: 0, height: 0,
      elapsed: index * 3800, painted: false, obstacles: [],
      pointer: { active: false, dragging: false, x: 0, y: 0, vx: 0, vy: 0 }
    };
    fields.push(field);
    on(toggle, 'click', function () { interactionCount++; setEnabled(!enabled); });
    on(host, 'pointermove', function (event) {
      if (!enabled || !supported || !field.visible || reducedMotion || document.hidden || event.pointerType === 'touch' || interactiveTarget(event)) { field.pointer.active = false; return; }
      var x = event.pageX - field.pageLeft, y = event.pageY - field.pageTop, pointer = field.pointer;
      pointer.vx = pointer.active ? clamp(x - pointer.x, -24, 24) : 0;
      pointer.vy = pointer.active ? clamp(y - pointer.y, -24, 24) : 0;
      pointer.x = x; pointer.y = y; pointer.active = true; pointer.dragging = !!event.buttons;
      interactionCount++;
    }, { passive: true });
    on(host, 'pointerdown', function (event) {
      if (interactiveTarget(event) || reducedMotion || !enabled || event.pointerType === 'touch') return;
      field.pointer.x = event.pageX - field.pageLeft; field.pointer.y = event.pageY - field.pageTop;
      field.pointer.active = true; field.pointer.dragging = true;
    }, { passive: true });
    ['pointerleave', 'pointercancel'].forEach(function (name) {
      on(host, name, function () { field.pointer.active = false; field.pointer.dragging = false; }, { passive: true });
    });
    on(window, 'pointerup', function () { field.pointer.dragging = false; }, { passive: true });
    on(host, 'click', function (event) { waveAt(field, event); });
  }
  function initialize() {
    if (closed || initialized) return;
    var shell = document.querySelector('.story-shell');
    var welcome = shell && shell.querySelector('.story-landing'), download = shell && shell.querySelector('.story-footer.story-download');
    if (!welcome || !download) return;
    initialized = true;
    liveHost = document.querySelector('.story-live');
    if (startupObserver) startupObserver.disconnect(); clearTimeout(startupTimer);
    style = document.createElement('style'); style.setAttribute('data-sjtu-particle-style', '');
    style.textContent = '.story-landing,.story-footer.story-download{isolation:isolate;overflow:hidden}.particle-canvas{position:absolute;inset:0;width:100%;height:100%;z-index:0;pointer-events:none!important}.story-landing>:not(.particle-canvas),.story-footer.story-download>:not(.particle-canvas){position:relative;z-index:1}.download-bottom{align-items:center;flex-wrap:wrap}.ink-motion-toggle{appearance:none;display:inline-flex;align-items:center;gap:7px;min-height:32px;padding:4px 0;border:0;background:transparent;color:#555;font:inherit;font-size:11px;line-height:1.5;cursor:pointer;white-space:nowrap;text-decoration:underline;text-underline-offset:4px;text-decoration-color:#b5b5b5}.ink-motion-toggle:before{content:"";width:6px;height:6px;border-radius:50%;background:#555}.ink-motion-toggle[aria-pressed="true"]:before{background:transparent;box-shadow:inset 0 0 0 1px #777}.ink-motion-toggle:hover{color:#111;text-decoration-color:#111}.ink-motion-toggle:focus-visible{outline:2px solid #555;outline-offset:5px}.ink-motion-toggle:disabled{cursor:default;color:#777}.particle-canvas[hidden]{display:none}@media(pointer:coarse){.ink-motion-toggle{min-height:44px}}';
    document.head.appendChild(style);
    makeField(welcome, 0); makeField(download, 1); fields.forEach(measure); headerHeight = readHeaderHeight();
    if (liveHost && window.MutationObserver) {
      liveObserver = new MutationObserver(function () {
        clearPointers(); lastTime = 0;
        if (!liveHost.hidden) waves.length = 0;
        refresh();
      });
      liveObserver.observe(liveHost, { attributes: true, attributeFilter: ['hidden'] });
    }
    if (window.IntersectionObserver) observeFields();
    else { on(window, 'scroll', updateVisibility, { passive: true }); updateVisibility(); }
    if (window.ResizeObserver) {
      resizeObserver = new ResizeObserver(measureAll); fields.forEach(function (field) {
        resizeObserver.observe(field.host);
        field.host.querySelectorAll(".download-layout,.download-copy,.download-channels").forEach(function(node){resizeObserver.observe(node);});
      });
    }
    on(window, 'resize', measureAll, { passive: true }); on(window, 'blur', clearPointers);
    on(document, 'visibilitychange', function () { clearPointers(); lastTime = 0; waves.length = 0; refresh(); });
    if (media.addEventListener) on(media, 'change', function (event) { reducedMotion = event.matches; clearPointers(); lastTime = 0; waves.length = 0; refresh(); });
    else if (media.addListener) {
      var changed = function (event) { reducedMotion = event.matches; clearPointers(); lastTime = 0; waves.length = 0; refresh(); };
      media.addListener(changed); listeners.push(function () { media.removeListener(changed); });
    }
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { if (!closed) measureAll(); });
    refresh();
  }
  function cleanup() {
    if (closed) return;
    closed = true; stop(); clearTimeout(startupTimer);
    if (startupObserver) startupObserver.disconnect();
    if (intersectionObserver) intersectionObserver.disconnect();
    if (resizeObserver) resizeObserver.disconnect();
    if (liveObserver) liveObserver.disconnect();
    listeners.forEach(function (remove) { remove(); }); listeners.length = 0;
    fields.forEach(function (field) { field.canvas.remove(); field.toggle.remove(); }); fields.length = 0; waves.length = 0;
    if (style) style.remove();
  }
  window.__SJTU_PARTICLES__ = { snapshot: snapshot, setEnabled: setEnabled, setMode: setMode, setDensity: setDensity, cleanup: cleanup };
  on(window, 'pagehide', function (event) {
    if (event.persisted) { suspended = true; stop(); clearPointers(); waves.length = 0; }
    else cleanup();
  });
  on(window, 'pageshow', function (event) {
    if (event.persisted && !closed) { suspended = false; lastTime = 0; if (initialized) measureAll(); else initialize(); }
  });
  initialize();
  if (!initialized) {
    if (window.MutationObserver) { startupObserver = new MutationObserver(initialize); startupObserver.observe(document, { childList: true, subtree: true }); }
    startupTimer = window.setTimeout(function () { if (startupObserver) startupObserver.disconnect(); startupTimer = null; }, 20000);
    on(document, 'DOMContentLoaded', initialize, { once: true });
  }
}());
