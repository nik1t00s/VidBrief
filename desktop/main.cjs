const {
  app,
  BrowserWindow,
  ipcMain,
  dialog,
  shell,
  clipboard,
} = require("electron");
const path = require("node:path"),
  fs = require("node:fs");
const { pathToFileURL } = require("node:url");
const { BackendBridge } = require("./backend-bridge.cjs");
const profile = process.argv.find((arg) => arg.startsWith("--profile-dir="));
if (profile) app.setPath("userData", path.resolve(profile.slice(14)));
const root = path.resolve(__dirname, ".."),
  renderer = path.join(root, "renderer/index.html");
let window,
  bridge,
  closing = false,
  prompt = false;
let importing = false;
async function receive(argv) {
  const files = argv.filter(arg => arg.startsWith("--import-file="));
  if (!files.length) return;
  const file = files[0].slice(14);
  const reply = argv.find(arg => arg.startsWith("--import-reply="))?.slice(15);
  let result;
  try {
    if (files.length !== 1 || !path.isAbsolute(file) || !/\.(mp4|mkv|mov|avi|webm|m4v|ts|mpeg|mpg|flv|wmv|mp3|wav|m4a|flac|aac|ogg|opus|m4b)$/i.test(file) || !fs.statSync(file, {throwIfNoEntry:false})?.isFile())
      throw Error("Нужен существующий файл видео или аудио.");
    if (closing || prompt || importing) throw Error("VidBrief занят. Повторите передачу.");
    importing = true;
    try {
      const state = await backend().request("snapshot");
      if (["running", "stopping"].includes(state.queue_status))
        throw Error("Дождитесь окончания текущей очереди VidBrief и повторите передачу.");
      await backend().request("add", {sources:[file],local:true});
      result = {ok:true};
    } finally { importing = false; }
  } catch (error) { result = {ok:false,error:error.message}; }
  if (/^\\\\\.\\pipe\\fluxgrab-vidbrief-[0-9a-f-]{36}$/i.test(reply || "")) {
    const socket = require("node:net").createConnection(reply);
    socket.on("error", () => socket.destroy());
    socket.setTimeout(3000, () => socket.destroy());
    socket.on("connect", () => socket.end(JSON.stringify({file,...result}) + "\n"));
  } else if (!result.ok && window && !window.isDestroyed()) {
    window.webContents.send("backend:error", result.error);
  }
}
function backend() {
  if (!bridge)
    bridge = new BackendBridge({
      packaged: app.isPackaged,
      root,
      resources: process.resourcesPath,
      profile: app.getPath("userData"),
      output: app.getPath("downloads"),
      onJob: (state) => {
        if (!window.isDestroyed())
          window.webContents.send("state:changed", state);
      },
      onError: (error) => {
        if (!window.isDestroyed())
          window.webContents.send("backend:error", error);
      },
    });
  return bridge;
}
function register(channel, handler) {
  ipcMain.handle(channel, (event, ...args) => {
    if (
      event.sender !== window.webContents ||
      event.senderFrame?.url !== pathToFileURL(renderer).href
    )
      throw new Error("Недопустимый источник команды.");
    return handler(...args);
  });
}
function createWindow() {
  window = new BrowserWindow({
    width: 1240,
    height: 850,
    minWidth: 860,
    minHeight: 640,
    title: "VidBrief",
    icon: path.join(root, "assets/icon.ico"),
    backgroundColor: "#f7f8fa",
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  window.setMenuBarVisibility(false);
  window.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  window.webContents.on("will-navigate", (event) => event.preventDefault());
  register("app:bootstrap", () => backend().request("bootstrap"));
  register("preferences:save", (patch) =>
    backend().request("configure", patch),
  );
  register("clipboard:read", () => clipboard.readText());
  register("files:pick", async () => {
    const picked = await dialog.showOpenDialog(window, {
      properties: ["openFile", "multiSelections"],
      filters: [
        {
          name: "Видео и аудио",
          extensions: [
            "mp4",
            "mkv",
            "mov",
            "avi",
            "webm",
            "mp3",
            "wav",
            "m4a",
            "flac",
            "aac",
          ],
        },
      ],
    });
    if (picked.canceled) return null;
    return backend().request("add", { sources: picked.filePaths, local: true });
  });
  register("models:list", () => backend().request("models"));
  register("result:export", (id, kind) =>
    backend().request("export", { id, kind }),
  );
  register("result:copy", async (id, kind) => {
    const result = await backend().request("result", { id, kind });
    clipboard.writeText(result.text);
    return true;
  });
  register("output:pick", async () => {
    const picked = await dialog.showOpenDialog(window, {
      properties: ["openDirectory", "createDirectory"],
    });
    if (picked.canceled) return null;
    await backend().request("configure", { output: picked.filePaths[0] });
    return picked.filePaths[0];
  });
  for (const [channel, method] of [
    ["queue:add", "add"],
    ["queue:start", "start"],
    ["queue:cancel", "cancel"],
    ["queue:retry", "retry"],
    ["queue:remove", "remove"],
    ["queue:clear", "clear"],
    ["state:snapshot", "snapshot"],
  ])
    register(channel, (params = {}) => {
      if (method === "start" && importing) throw Error("Подождите, пока VidBrief добавит файл.");
      return backend().request(method, params);
    });
  register("result:show", (id, index = 0) => {
    const job = bridge?.snapshot?.jobs.find((job) => job.id === id);
    if (
      !Number.isInteger(index) ||
      index < 0 ||
      !job?.outputs[index] ||
      !fs.existsSync(job.outputs[index])
    )
      throw new Error("Результат не найден.");
    shell.showItemInFolder(job.outputs[index]);
    return true;
  });
  register("output:open", async () => {
    const data = await backend().request("bootstrap");
    if (!fs.existsSync(data.preferences.output))
      throw new Error("Папка появится после первой загрузки.");
    const error = await shell.openPath(data.preferences.output);
    if (error) throw new Error(error);
    return true;
  });
  window.on("close", async (event) => {
    if (closing) return;
    event.preventDefault();
    if (prompt) return;
    prompt = true;
    if (["running", "stopping"].includes(bridge?.snapshot?.queue_status)) {
      const answer = await dialog.showMessageBox(window, {
        type: "question",
        buttons: ["Продолжить обработку", "Остановить и закрыть"],
        defaultId: 0,
        cancelId: 0,
        message: "Видео ещё обрабатывается.",
        detail:
          "Готовые транскрипты и результаты останутся в библиотеке. Текущее задание будет остановлено, временное аудио удалено.",
      });
      if (answer.response === 0) {
        prompt = false;
        return;
      }
    }
    if (bridge && !(await bridge.dispose())) {
      prompt = false;
      await dialog.showMessageBox(window, {
        type: "error",
        message: "Не удалось остановить загрузчик. Окно осталось открытым.",
      });
      return;
    }
    closing = true;
    window.close();
  });
  window
    .loadFile(renderer)
    .catch((error) => dialog.showErrorBox("VidBrief", error.message));
}
if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.whenReady().then(() => { createWindow(); void receive(process.argv); });
  app.on("second-instance", (_event, argv) => {
    window?.show();
    window?.focus();
    void app.whenReady().then(() => receive(argv));
  });
  app.on("before-quit", (event) => {
    if (bridge && !bridge.closed && !closing) {
      event.preventDefault();
      window.close();
    }
  });
  app.on("window-all-closed", () => app.quit());
}
