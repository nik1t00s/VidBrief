const { test, expect, _electron: electron } = require("@playwright/test");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const http = require("node:http");
const root = path.resolve(__dirname, "../..");
let application, page, profile, server, endpoint, requests;
async function launch() {
  application = await electron.launch({
    executablePath: process.env.VIDBRIEF_EXECUTABLE || require("electron"),
    args: [
      ...(process.env.VIDBRIEF_EXECUTABLE ? [] : [root]),
      `--profile-dir=${profile}`,
    ],
    env: {
      ...process.env,
      VIDBRIEF_MODEL_CACHE: path.join(root, ".verification/models"),
      HF_HOME: path.join(root, ".verification/huggingface"),
      HF_HUB_OFFLINE: "1",
      NO_PROXY: "localhost,127.0.0.1",
    },
    timeout: 30000,
  });
  page = await application.firstWindow();
  await page.getByRole("heading", { name: "Освободите время" }).waitFor();
  await page.evaluate(
    async (endpoint) =>
      window.vidbrief.preferences({
        whisper_size: "tiny",
        language: "en",
        lmstudio_url: endpoint,
        summary_model: "summary",
        translate_model: "translation",
      }),
    endpoint,
  );
}
test.beforeEach(async () => {
  profile = fs.mkdtempSync(path.join(os.tmpdir(), "vidbrief-e2e-"));
  requests = [];
  server = http.createServer(async (req, res) => {
    if (req.url === "/speech.wav") {
      res.writeHead(200, {
        "Content-Type": "audio/wav",
        "Content-Length": fs.statSync(
          path.join(root, ".verification/speech.wav"),
        ).size,
      });
      fs.createReadStream(path.join(root, ".verification/speech.wav")).pipe(
        res,
      );
      return;
    }
    if (req.url === "/v1/models") {
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(
        JSON.stringify({ data: [{ id: "summary" }, { id: "translation" }] }),
      );
      return;
    }
    if (req.url === "/v1/chat/completions") {
      let body = "";
      for await (const chunk of req) body += chunk;
      const request = JSON.parse(body);
      requests.push(request);
      if (request.model === "fail") {
        res.writeHead(500);
        res.end("Test model error");
        return;
      }
      res.writeHead(200, { "Content-Type": "text/event-stream" });
      if (request.model === "slow") {
        const interval = setInterval(
          () =>
            res.write(
              "data: " +
                JSON.stringify({
                  choices: [{ delta: { content: "Thinking " } }],
                }) +
                "\n\n",
            ),
          200,
        );
        res.on("close", () => clearInterval(interval));
        return;
      }
      const content =
        request.model === "translation"
          ? "Сегодня мы проверяем приложение. Встреча начинается в девять утра."
          : "Краткая выжимка\n\n• Встреча начинается в девять утра.\n• Команда подготовит понятные заметки.";
      res.write('data: {"choices":[]}\n\n');
      for (const piece of [content.slice(0, 20), content.slice(20)])
        res.write(
          "data: " +
            JSON.stringify({ choices: [{ delta: { content: piece } }] }) +
            "\n\n",
        );
      res.end("data: [DONE]\n\n");
      return;
    }
    res.writeHead(404);
    res.end();
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  endpoint = `http://127.0.0.1:${server.address().port}/v1`;
  await launch();
});
test.afterEach(async () => {
  if (application) {
    await application
      .evaluate(({ dialog }) => {
        dialog.showMessageBox = async () => ({ response: 1 });
      })
      .catch(() => {});
    await application.close().catch(() => {});
  }
  server.closeAllConnections();
  await new Promise((resolve) => server.close(resolve));
  fs.rmSync(profile, { recursive: true, force: true });
});
async function addFile() {
  await application.evaluate(
    ({ dialog }, file) => {
      dialog.showOpenDialog = async () => ({
        canceled: false,
        filePaths: [file],
      });
    },
    path.join(root, ".verification/speech.wav"),
  );
  await page.getByRole("button", { name: "Файлы", exact: true }).click();
  await expect(page.locator(".job-card")).toHaveCount(1);
}
async function run() {
  await page
    .getByRole("button", { name: "Начать обработку", exact: true })
    .click();
}
async function completed() {
  await expect
    .poll(
      async () =>
        page.evaluate(
          async () => (await window.vidbrief.bootstrap()).snapshot.queue_status,
        ),
      { timeout: 45000 },
    )
    .toBe("completed");
}

test("real speech, summary, translation, timecodes and exports", async () => {
  await page.evaluate(() =>
    window.vidbrief.preferences({ do_translate: true }),
  );
  await addFile();
  await run();
  await completed();
  const boot = await page.evaluate(() => window.vidbrief.bootstrap());
  const job = boot.snapshot.jobs[0];
  expect(job.status).toBe("success");
  expect(job.transcript.toLowerCase()).toContain("meeting");
  expect(job.segments.length).toBeGreaterThan(0);
  expect(job.summary).toContain("девять");
  expect(job.translation).toContain("Сегодня");
  expect(boot.health.bundled).toBe(!!process.env.VIDBRIEF_EXECUTABLE);
  expect(requests.every((r) => r.messages[1].content.includes("meeting"))).toBe(
    true,
  );
  await page.getByRole("tab", { name: "Транскрипт", exact: true }).click();
  await expect(page.locator(".segment")).toHaveCount(job.segments.length);
  const output = path.join(profile, "exports");
  await page.evaluate(
    (output) => window.vidbrief.preferences({ output }),
    output,
  );
  await page.getByRole("button", { name: "Сохранить .txt" }).click();
  await expect(page.getByRole("status")).toContainText("Сохранено:");
  await page.getByRole("button", { name: "Сохранить .txt" }).click();
  await expect.poll(() => fs.readdirSync(output).length).toBe(2);
  expect(
    fs.readFileSync(path.join(output, fs.readdirSync(output)[0]), "utf8"),
  ).toContain("meeting");
  await application.evaluate(({ clipboard }) => {
    clipboard.writeText = (text) => {
      globalThis.__copied = text;
    };
  });
  await page.getByRole("button", { name: "Копировать", exact: true }).click();
  expect(await application.evaluate(() => globalThis.__copied)).toContain(
    "meeting",
  );
  await application.close();
  await launch();
  await page.getByRole("button", { name: /Библиотека/ }).click();
  await expect(page.locator(".job-card")).toHaveCount(1);
  await page.getByRole("tab", { name: "Транскрипт", exact: true }).click();
  await expect(page.locator(".segment")).toHaveCount(job.segments.length);
});

test("actual HTTP download, cleanup and local original survives", async () => {
  await page.evaluate(() => window.vidbrief.preferences({ do_summary: false }));
  const address = endpoint.replace("/v1", "/speech.wav");
  await page.getByLabel("Ссылка на видео").fill(address);
  await page.getByRole("button", { name: "Добавить", exact: true }).click();
  await run();
  await completed();
  const job = (await page.evaluate(() => window.vidbrief.bootstrap())).snapshot
    .jobs[0];
  expect(job.status).toBe("success");
  expect(job.transcript.toLowerCase()).toContain("application");
  expect(fs.existsSync(path.join(root, ".verification/speech.wav"))).toBe(true);
});

test("model error retains transcript and queue continues", async () => {
  await page.evaluate(() =>
    window.vidbrief.preferences({ summary_model: "fail" }),
  );
  await addFile();
  await run();
  await completed();
  await expect(page.locator(".reader-error")).toBeVisible();
  await page.getByRole("tab", { name: "Транскрипт", exact: true }).click();
  expect(await page.locator(".segments").innerText()).toContain("meeting");
  await page.evaluate(() =>
    window.vidbrief.preferences({ summary_model: "summary" }),
  );
  await page.getByRole("button", { name: /Повторить speech/ }).click();
  await run();
  await completed();
  const state = (await page.evaluate(() => window.vidbrief.bootstrap()))
    .snapshot;
  expect(state.jobs[0].status).toBe("success");
});

test("cancel during real streaming retains transcript and retry works", async () => {
  await page.evaluate(() =>
    window.vidbrief.preferences({ summary_model: "slow" }),
  );
  await addFile();
  await run();
  await expect
    .poll(
      async () =>
        (await page.evaluate(() => window.vidbrief.bootstrap())).snapshot
          .jobs[0].phase,
      { timeout: 45000 },
    )
    .toBe("summarizing");
  await page.getByRole("button", { name: "Остановить", exact: true }).click();
  await expect
    .poll(
      async () =>
        (await page.evaluate(() => window.vidbrief.bootstrap())).snapshot
          .queue_status,
    )
    .toBe("stopped");
  let job = (await page.evaluate(() => window.vidbrief.bootstrap())).snapshot
    .jobs[0];
  expect(job.status).toBe("cancelled");
  expect(job.transcript).toContain("meeting");
  await page.evaluate(() =>
    window.vidbrief.preferences({ summary_model: "summary" }),
  );
  await page.getByRole("button", { name: /Повторить speech/ }).click();
  await run();
  await completed();
  job = (await page.evaluate(() => window.vidbrief.bootstrap())).snapshot
    .jobs[0];
  expect(job.status).toBe("success");
});

test("settings, explicit model list and invalid atomic batch", async () => {
  await page
    .getByLabel("Ссылка на видео")
    .fill("https://example.com/video\nbad");
  await page.getByRole("button", { name: "Добавить", exact: true }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page.locator(".job-card")).toHaveCount(0);
  await page.getByRole("button", { name: "Настройки", exact: true }).click();
  await page.getByLabel("Сервер LM Studio").fill(endpoint.replace("/v1", ""));
  await page.getByRole("button", { name: "Получить список моделей" }).click();
  await expect(page.getByRole("status")).toContainText("Доступно моделей: 2");
  await page.getByLabel("Модель для выжимки").fill("summary");
  await page.getByRole("button", { name: "Сохранить настройки" }).click();
  await expect(page.getByRole("status")).toContainText("Настройки сохранены");
  await page.getByRole("button", { name: "Тёмная тема" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await application.close();
  await launch();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  expect(requests.length).toBe(0);
});

test("light dark layouts, small windows, zoom and keyboard", async () => {
  await page.getByLabel("Ссылка на видео").fill("https://example.com/meeting");
  await page.getByRole("button", { name: "Добавить", exact: true }).click();
  fs.mkdirSync(path.join(root, "docs/screenshots"), { recursive: true });
  for (const [width, height] of [
    [1240, 850],
    [1024, 720],
    [860, 640],
  ]) {
    await application.evaluate(
      ({ BrowserWindow }, size) =>
        BrowserWindow.getAllWindows()[0].setSize(...size),
      [width, height],
    );
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    const bounds = await page.locator(".queue-panel").boundingBox(),
      reader = await page.locator(".reader-panel").boundingBox();
    expect(bounds.x + bounds.width).toBeLessThanOrEqual(reader.x + 1);
  }
  await application.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows()[0].setSize(1240, 850),
  );
  await page.screenshot({
    path: path.join(root, "docs/screenshots/studio-light.png"),
  });
  await page.getByRole("button", { name: "Тёмная тема" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.waitForTimeout(300);
  await page.screenshot({
    path: path.join(root, "docs/screenshots/studio-dark.png"),
    animations: "disabled",
  });
  await application.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows()[0].webContents.setZoomFactor(1.5),
  );
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.keyboard.press("Tab");
  expect(
    await page.evaluate(() => document.activeElement !== document.body),
  ).toBe(true);
  await page.getByRole("button", { name: "Настройки", exact: true }).click();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
});

test("close active task can continue then stop; renderer sandbox", async () => {
  expect(await page.evaluate(() => typeof window.require)).toBe("undefined");
  await page.evaluate(() =>
    window.vidbrief.preferences({ summary_model: "slow" }),
  );
  await addFile();
  await run();
  await expect
    .poll(
      async () =>
        (await page.evaluate(() => window.vidbrief.bootstrap())).snapshot
          .jobs[0].phase,
      { timeout: 45000 },
    )
    .toBe("summarizing");
  await application.evaluate(({ dialog, BrowserWindow }) => {
    dialog.showMessageBox = async () => ({ response: 0 });
    BrowserWindow.getAllWindows()[0].close();
  });
  await expect(
    page.getByRole("button", { name: "Остановить", exact: true }),
  ).toBeVisible();
  const pid = await application.evaluate(
    () =>
      process
        ._getActiveHandles()
        .find((handle) =>
          handle.spawnargs?.some((arg) =>
            /worker\.py|vidbrief-backend\.exe/.test(arg),
          ),
        )?.pid,
  );
  expect(pid).toBeGreaterThan(0);
  const exit = application.waitForEvent("close");
  await application.evaluate(({ dialog, BrowserWindow }) => {
    dialog.showMessageBox = async () => ({ response: 1 });
    BrowserWindow.getAllWindows()[0].close();
  });
  await exit;
  application = null;
  await expect
    .poll(() => {
      try {
        process.kill(pid, 0);
        return true;
      } catch {
        return false;
      }
    })
    .toBe(false);
});
