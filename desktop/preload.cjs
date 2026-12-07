const { contextBridge, ipcRenderer } = require("electron");
const call = (channel, ...args) => ipcRenderer.invoke(channel, ...args);
const listen = (channel, fn) => {
  const listener = (_, data) => fn(data);
  ipcRenderer.on(channel, listener);
  return () => ipcRenderer.removeListener(channel, listener);
};
contextBridge.exposeInMainWorld("vidbrief", {
  bootstrap: () => call("app:bootstrap"),
  preferences: (patch) => call("preferences:save", patch),
  clipboard: () => call("clipboard:read"),
  pickOutput: () => call("output:pick"),
  add: (sources) => call("queue:add", { sources }),
  pickFiles: () => call("files:pick"),
  models: () => call("models:list"),
  export: (id, kind) => call("result:export", id, kind),
  copy: (id, kind) => call("result:copy", id, kind),
  start: () => call("queue:start"),
  cancel: () => call("queue:cancel"),
  retry: (id) => call("queue:retry", { id }),
  remove: (id) => call("queue:remove", { id }),
  clear: () => call("queue:clear"),
  snapshot: () => call("state:snapshot"),
  reveal: (id, index = 0) => call("result:show", id, index),
  openOutput: () => call("output:open"),
  onState: (fn) => listen("state:changed", fn),
  onError: (fn) => listen("backend:error", fn),
});
