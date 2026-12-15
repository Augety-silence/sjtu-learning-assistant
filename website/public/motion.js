(function () {
  'use strict';

  if (window.__SJTU_MOTION__ && typeof window.__SJTU_MOTION__.cleanup === 'function') {
    window.__SJTU_MOTION__.cleanup();
  }

  var reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  var fine = window.matchMedia('(hover: hover) and (pointer: fine)');
  var shell = null;
  var progress = null;
  var menu = null;
  var bootstrap = 0;
  var frame = 0;
  var scanFrame = 0;
  var observer = null;
  var contentObserver = null;
  var stopped = false;
  var reading = 0;
  var revealed = new Set();
  var targets = new Set();
  var buttons = new Map();
  var animations = new Set();
  var animatedNodes = new Map();
  var pendingTarget = null;
  var pendingDirection = 1;
  var requestedIndex = null;
  var disposers = [];
  var oldMotionAttribute = null;
  var oldPausedAttribute = null;

  function listen(target, type, handler, options) {
    target.addEventListener(type, handler, options);
    disposers.push(function () { target.removeEventListener(type, handler, options); });
  }

  function mediaListen(query, handler) {
    if (query.addEventListener) listen(query, 'change', handler);
    else {
      query.addListener(handler);
      disposers.push(function () { query.removeListener(handler); });
    }
  }

  function cancelAnimations() {
    animations.forEach(function (animation) {
      var node = animatedNodes.get(animation);
      if (node) node.classList.remove('is-sjtu-ink');
      animation.cancel();
    });
    animations.clear();
    animatedNodes.clear();
  }

  function animate(node, keyframes, options) {
    if (stopped || reduced.matches || document.hidden || typeof node.animate !== 'function') return null;
    var animation = node.animate(keyframes, Object.assign({
      duration: 180,
      easing: 'cubic-bezier(.22,1,.36,1)',
      fill: 'none'
    }, options));
    animations.add(animation);
    if (keyframes.some(function (keyframe) { return Boolean(keyframe.clipPath); })) {
      node.classList.add('is-sjtu-ink');
      animatedNodes.set(animation, node);
    }
    function release() {
      animations.delete(animation);
      if (animatedNodes.has(animation)) {
        node.classList.remove('is-sjtu-ink');
        animatedNodes.delete(animation);
      }
    }
    animation.onfinish = release;
    animation.oncancel = release;
    return animation;
  }

  function resetButton(button, state) {
    if (state.frame) window.cancelAnimationFrame(state.frame);
    state.frame = 0;
    state.rect = null;
    button.style.setProperty('--sjtu-mx', '0px');
    button.style.setProperty('--sjtu-my', '0px');
    button.classList.remove('is-sjtu-pressed');
  }

  function resetButtons() {
    buttons.forEach(function (state, button) { resetButton(button, state); });
  }

  function bindButton(button) {
    if (buttons.has(button)) return;
    var state = {
      frame: 0,
      rect: null,
      x: 0,
      y: 0,
      originalX: button.style.getPropertyValue('--sjtu-mx'),
      originalY: button.style.getPropertyValue('--sjtu-my'),
      priorityX: button.style.getPropertyPriority('--sjtu-mx'),
      priorityY: button.style.getPropertyPriority('--sjtu-my')
    };
    buttons.set(button, state);
    function canMove(event) {
      return fine.matches && !reduced.matches && !document.hidden && event.pointerType === 'mouse';
    }
    listen(button, 'pointerenter', function (event) {
      if (canMove(event)) state.rect = button.getBoundingClientRect();
    });
    listen(button, 'pointermove', function (event) {
      if (!canMove(event) || event.buttons || !state.rect) return;
      state.x = Math.max(-2, Math.min(2, (event.clientX - state.rect.left - state.rect.width / 2) * .035));
      state.y = Math.max(-2, Math.min(2, (event.clientY - state.rect.top - state.rect.height / 2) * .035));
      if (state.frame) return;
      state.frame = window.requestAnimationFrame(function () {
        state.frame = 0;
        if (stopped || document.hidden || reduced.matches || !fine.matches) return;
        button.style.setProperty('--sjtu-mx', state.x.toFixed(2) + 'px');
        button.style.setProperty('--sjtu-my', state.y.toFixed(2) + 'px');
      });
    }, {passive: true});
    ['pointerleave', 'pointercancel', 'blur'].forEach(function (type) {
      listen(button, type, function () { resetButton(button, state); });
    });
    listen(button, 'keydown', function (event) {
      if (event.key === 'Enter') button.classList.add('is-sjtu-pressed');
    });
    listen(button, 'keyup', function () { resetButton(button, state); });
    listen(button, 'click', function () { resetButton(button, state); });
  }

  function canMask() {
    return window.CSS && window.CSS.supports('clip-path', 'polygon(0 0,100% 0,100% 100%,0 100%)');
  }

  function inkEntrance(heading) {
    if (!canMask()) return;
    // 三层笔势连成一条序列；遮罩只作用于原始标题，断行与字形保持。
    animate(heading, [
      {clipPath: 'polygon(0 0,1% 0,0 34%,0 34%,0 67%,0 67%,0 100%,0 100%)', offset: 0},
      {clipPath: 'polygon(0 0,32% 0,22% 34%,13% 34%,5% 67%,0 67%,0 100%,0 100%)', offset: .18},
      {clipPath: 'polygon(0 0,91% 0,77% 34%,61% 34%,43% 67%,27% 67%,16% 100%,0 100%)', offset: .47},
      {clipPath: 'polygon(0 0,100% 0,100% 34%,100% 34%,96% 67%,88% 67%,74% 100%,0 100%)', offset: .76},
      {clipPath: 'polygon(0 0,100% 0,100% 34%,100% 34%,100% 67%,100% 67%,100% 100%,0 100%)', offset: 1}
    ], {duration: 720, easing: 'cubic-bezier(.16,1,.3,1)'});
  }

  function navigationMask(target, direction) {
    if (!canMask()) return;
    var heading = target.querySelector('.story-copy h1, .story-copy h2, .download-copy h1, .download-copy h2');
    if (!heading) return;
    animate(heading, [
      {clipPath: direction > 0 ? 'inset(0 0 84% 0)' : 'inset(84% 0 0 0)'},
      {clipPath: 'inset(0 0 0 0)'}
    ], {duration: 180, easing: 'cubic-bezier(.22,1,.36,1)'});
  }

  function reveal(target) {
    if (revealed.has(target) || stopped || document.hidden) return;
    revealed.add(target);
    if (observer) observer.unobserve(target);
    if (reduced.matches) return;
    if (target.classList.contains('story-page')) return;
    var heading = target.querySelector('.download-copy h1, .download-copy h2');
    if (heading && target !== pendingTarget) inkEntrance(heading);
  }

  function navigationFeedback(event) {
    if (stopped || document.hidden || reduced.matches || !event.target.closest) return;
    var link = event.target.closest('a[href^="#"]');
    var previous = event.target.closest('.story-page-prev');
    var next = event.target.closest('.story-page-next');
    if (!link && !previous && !next) return;
    if ((previous && previous.disabled) || (next && next.disabled)) return;
    var pages = Array.from(shell.querySelectorAll('.story-landing, .story-page, .story-footer.story-download'));
    var current = requestedIndex;
    if (current === null) {
      var active = window.__SJTU_SCROLL_SHOWCASE__;
      var page = active && active.snapshot ? active.snapshot().page : '';
      current = pages.findIndex(function (item) { return item.id === page; });
      if (current < 0) current = 0;
    }
    var targetIndex = link ? pages.findIndex(function (item) { return item.id === link.hash.slice(1); }) :
      Math.max(0, Math.min(pages.length - 1, current + (next ? 1 : -1)));
    if (targetIndex < 0) return;
    cancelAnimations();
    pendingDirection = targetIndex < current ? -1 : 1;
    pendingTarget = pages[targetIndex];
    requestedIndex = targetIndex;
    scheduleProgress();
  }

  function scan() {
    scanFrame = 0;
    if (stopped || !shell) return;
    shell.querySelectorAll('.download-primary').forEach(bindButton);
    shell.querySelectorAll('.story-landing, .story-footer.story-download, .story-page').forEach(function (target) {
      if (targets.has(target)) return;
      targets.add(target);
      if (observer) observer.observe(target);
      else reveal(target);
    });
  }

  function scheduleScan() {
    if (!scanFrame && !stopped && !document.hidden) scanFrame = window.requestAnimationFrame(scan);
  }

  function updateProgress() {
    frame = 0;
    if (stopped || !shell || !progress || document.hidden) return;
    var scroll = document.scrollingElement || document.documentElement;
    var bounds = shell.getBoundingClientRect();
    var viewportHeight = scroll.clientHeight || window.innerHeight;
    var start = bounds.top + scroll.scrollTop;
    var range = Math.max(0, bounds.height - viewportHeight);
    reading = range ? Math.max(0, Math.min(1, (scroll.scrollTop - start) / range)) : 0;
    progress.style.transform = 'scaleX(' + reading.toFixed(6) + ')';
    if (pendingTarget) {
      var destination = pendingTarget.getBoundingClientRect();
      if (destination.top < viewportHeight * .32 && destination.bottom > viewportHeight * .45) {
        var target = pendingTarget;
        pendingTarget = null;
        revealed.add(target);
        if (observer) observer.unobserve(target);
        navigationMask(target, pendingDirection);
        requestedIndex = null;
      }
    }
  }

  function scheduleProgress() {
    if (!frame && !stopped && !document.hidden) frame = window.requestAnimationFrame(updateProgress);
  }

  function visibility() {
    if (!shell) return;
    if (document.hidden) {
      shell.setAttribute('data-sjtu-motion-paused', '');
      if (frame) window.cancelAnimationFrame(frame);
      if (scanFrame) window.cancelAnimationFrame(scanFrame);
      frame = scanFrame = 0;
      cancelAnimations();
      pendingTarget = null;
      requestedIndex = null;
      resetButtons();
    } else {
      shell.removeAttribute('data-sjtu-motion-paused');
      scan();
      scheduleProgress();
      targets.forEach(function (target) {
        if (!revealed.has(target)) {
          var rect = target.getBoundingClientRect();
          if (rect.bottom > 72 && rect.top < window.innerHeight * .85) reveal(target);
        }
      });
    }
  }

  function preferenceChanged() {
    resetButtons();
    cancelAnimations();
    pendingTarget = null;
    requestedIndex = null;
    if (reduced.matches) targets.forEach(function (target) {
      revealed.add(target);
      if (observer) observer.unobserve(target);
    });
  }

  function initialize() {
    if (stopped || shell) return Boolean(shell);
    var candidate = document.querySelector('.story-shell');
    if (!candidate) return false;
    shell = candidate;
    oldMotionAttribute = shell.getAttribute('data-sjtu-motion');
    oldPausedAttribute = shell.getAttribute('data-sjtu-motion-paused');
    shell.setAttribute('data-sjtu-motion', '');
    var header = shell.querySelector('.story-header');
    if (header) {
      progress = document.createElement('div');
      progress.className = 'motion-progress sjtu-motion-progress';
      progress.setAttribute('aria-hidden', 'true');
      header.appendChild(progress);
    }
    if (typeof window.IntersectionObserver === 'function') {
      observer = new window.IntersectionObserver(function (entries) {
        entries.forEach(function (entry) { if (entry.isIntersecting) reveal(entry.target); });
      }, {threshold: .12, rootMargin: '-72px 0px -6% 0px'});
    }
    menu = shell.querySelector('.story-menu');
    if (menu) {
      var menuAnimation = null;
      listen(menu, 'toggle', function () {
        if (menuAnimation) menuAnimation.cancel();
        menuAnimation = null;
        if (!menu.open) return;
        var nav = menu.querySelector('.story-nav');
        if (nav) menuAnimation = animate(nav, [{opacity: .84, transform: 'translateY(-2px)'}, {opacity: 1, transform: 'translateY(0)'}], {duration: 110});
      });
    }
    if (typeof window.MutationObserver === 'function') {
      contentObserver = new window.MutationObserver(function (records) {
        var relevant = records.some(function (record) {
          return Array.from(record.addedNodes).some(function (node) {
            return node.nodeType === 1 && (node.matches('.story-page, .story-landing, .story-download, .download-primary') || node.querySelector('.story-page, .download-primary'));
          });
        });
        if (relevant) { scheduleScan(); scheduleProgress(); }
      });
      contentObserver.observe(shell, {childList: true, subtree: true});
    }
    listen(window, 'scroll', scheduleProgress, {passive: true});
    listen(shell, 'click', navigationFeedback, {capture: true});
    listen(window, 'resize', function () { resetButtons(); scheduleProgress(); }, {passive: true});
    listen(window, 'blur', resetButtons);
    listen(document, 'visibilitychange', visibility);
    mediaListen(reduced, preferenceChanged);
    mediaListen(fine, preferenceChanged);
    scan();
    updateProgress();
    if (document.hidden) visibility();
    return true;
  }

  function cleanup() {
    if (stopped) return;
    stopped = true;
    window.clearInterval(bootstrap);
    if (frame) window.cancelAnimationFrame(frame);
    if (scanFrame) window.cancelAnimationFrame(scanFrame);
    frame = scanFrame = 0;
    if (observer) observer.disconnect();
    if (contentObserver) contentObserver.disconnect();
    cancelAnimations();
    resetButtons();
    disposers.splice(0).forEach(function (dispose) { dispose(); });
    buttons.forEach(function (state, button) {
      if (state.originalX) button.style.setProperty('--sjtu-mx', state.originalX, state.priorityX);
      else button.style.removeProperty('--sjtu-mx');
      if (state.originalY) button.style.setProperty('--sjtu-my', state.originalY, state.priorityY);
      else button.style.removeProperty('--sjtu-my');
    });
    if (progress) progress.remove();
    if (shell) {
      if (oldMotionAttribute === null) shell.removeAttribute('data-sjtu-motion');
      else shell.setAttribute('data-sjtu-motion', oldMotionAttribute);
      if (oldPausedAttribute === null) shell.removeAttribute('data-sjtu-motion-paused');
      else shell.setAttribute('data-sjtu-motion-paused', oldPausedAttribute);
    }
  }

  window.__SJTU_MOTION__ = {
    snapshot: function () {
      return {
        initialized: Boolean(shell),
        cleaned: stopped,
        reducedMotion: reduced.matches,
        finePointer: fine.matches,
        hidden: document.hidden,
        progress: Number(reading.toFixed(5)),
        pages: targets.size,
        revealed: revealed.size,
        downloadButtons: buttons.size,
        activeAnimations: animations.size,
        menuOpen: Boolean(menu && menu.open),
        maxMagnetOffset: 2,
        authoredDuration: 720
      };
    },
    cleanup: cleanup
  };

  // document.write 可重建宿主；先等待壳出现，再绑定当前文档的节点。
  if (!initialize()) {
    var deadline = Date.now() + 30000;
    bootstrap = window.setInterval(function () {
      if (initialize() || stopped || Date.now() > deadline) window.clearInterval(bootstrap);
    }, 80);
  }
}());
