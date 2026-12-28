// Only recurring UI work belongs here. Bridge deadlines and the microphone
// recording limit must continue to expire even if the window is covered.
declare global {
  interface Window {
    __sjtuOccluded?: boolean;
  }
}

type Task = {
  callback: () => void;
  delay: number;
  repeat: boolean;
  due: number;
  token?: number;
};
const tasks = new Map<number, Task>();
let nextId = 0;
let paused = false;

function arm(id: number, task: Task) {
  if (paused) return;
  task.token = window.setTimeout(
    () => {
      if (paused || !tasks.has(id)) return;
      if (task.repeat) {
        task.due = Date.now() + task.delay;
        arm(id, task);
      } else {
        tasks.delete(id);
      }
      task.callback();
    },
    Math.max(0, task.due - Date.now()),
  );
}

function schedule(callback: () => void, delay: number, repeat: boolean) {
  const id = ++nextId;
  const task = { callback, delay, repeat, due: Date.now() + delay };
  tasks.set(id, task);
  arm(id, task);
  return id;
}

function cancel(id?: number) {
  if (id === undefined) return;
  const task = tasks.get(id);
  if (task) window.clearTimeout(task.token);
  tasks.delete(id);
}

// Use standard browser timers until the desktop visibility listener is installed.
let installed = false;
export const uiClock = {
  setInterval: (callback: () => void, delay: number) =>
    installed
      ? schedule(callback, delay, true)
      : window.setInterval(callback, delay),
  setTimeout: (callback: () => void, delay: number) =>
    installed
      ? schedule(callback, delay, false)
      : window.setTimeout(callback, delay),
  clearInterval: (id?: number) =>
    installed ? cancel(id) : window.clearInterval(id),
  clearTimeout: (id?: number) =>
    installed ? cancel(id) : window.clearTimeout(id),
};

function update() {
  const hidden = Boolean(window.__sjtuOccluded);
  if (paused === hidden) return;
  paused = hidden;
  document.documentElement.toggleAttribute("data-occluded", hidden);
  for (const [id, task] of tasks) {
    if (hidden) window.clearTimeout(task.token);
    else arm(id, task);
  }
}

export function installWindowVisibility() {
  installed = true;
  window.addEventListener("sjtu-window-occlusion", update);
  update();
  return () => {
    window.removeEventListener("sjtu-window-occlusion", update);
    for (const id of tasks.keys()) cancel(id);
    document.documentElement.removeAttribute("data-occluded");
    paused = installed = false;
  };
}
