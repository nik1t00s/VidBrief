import { useEffect, useState } from "react";
import {
  AudioLines,
  BookOpen,
  Check,
  ChevronRight,
  Clipboard,
  Copy,
  Download,
  FileAudio,
  FolderOpen,
  Globe2,
  Layers,
  LoaderCircle,
  Moon,
  Play,
  Plus,
  RefreshCw,
  Search,
  Settings2,
  Sparkles,
  Square,
  Sun,
  Trash2,
  X,
} from "lucide-react";
import type { Bootstrap, Job, Kind, Preferences, Snapshot } from "./types";
const api = window.vidbrief;
const names: Record<string, string> = {
  queued: "В очереди",
  running: "Обработка",
  success: "Готово",
  error: "Ошибка",
  cancelled: "Остановлено",
  loading: "Подготовка аудио",
  transcribing: "Распознавание речи",
  summarizing: "Выжимка",
  translating: "Перевод",
  done: "Готово",
};
const tabs: { key: Kind; title: string }[] = [
  { key: "summary", title: "Выжимка" },
  { key: "transcript", title: "Транскрипт" },
  { key: "translation", title: "Перевод" },
];
function time(value: number) {
  const total = Math.floor(value);
  return [Math.floor(total / 3600), Math.floor(total / 60) % 60, total % 60]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
}
export default function App() {
  const [boot, setBoot] = useState<Bootstrap | null>(null),
    [state, setState] = useState<Snapshot>({
      revision: 0,
      jobs: [],
      queue_status: "idle",
      warning: "",
    }),
    [page, setPage] = useState<"queue" | "library" | "settings">("queue");
  const [selected, setSelected] = useState(""),
    [kind, setKind] = useState<Kind>("summary"),
    [url, setUrl] = useState(""),
    [query, setQuery] = useState(""),
    [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [pending, setPending] = useState(false),
    [models, setModels] = useState<string[]>([]),
    [draft, setDraft] = useState<Preferences | null>(null),
    [logOpen, setLogOpen] = useState(false);
  const update = (value: Snapshot) =>
    setState((previous) =>
      value.revision >= previous.revision ? value : previous,
    );
  useEffect(() => {
    const stop = api.onState(update),
      failure = api.onError(setError);
    api
      .bootstrap()
      .then((value) => {
        setBoot(value);
        setDraft(value.preferences);
        update(value.snapshot);
        document.documentElement.dataset.theme = value.preferences.theme;
      })
      .catch((e) => setError(String(e)));
    return () => {
      stop();
      failure();
    };
  }, []);
  async function act<T>(
    operation: () => Promise<T>,
    success?: (result: T) => void,
  ) {
    setPending(true);
    setError("");
    setNotice("");
    try {
      const result = await operation();
      success?.(result);
      return result;
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setPending(false);
    }
  }
  const active = ["running", "stopping"].includes(state.queue_status),
    job = state.jobs.find((j) => j.id === selected) ?? state.jobs.at(-1);
  const jobs = state.jobs.filter(
    (j) =>
      (page !== "library" || !!j.transcript) &&
      (!query ||
        `${j.title} ${j.display_url}`
          .toLowerCase()
          .includes(query.toLowerCase())),
  );
  async function savePreferences(patch: Partial<Preferences>) {
    await act(
      () => api.preferences(patch),
      (value) => {
        setBoot(value);
        setDraft(value.preferences);
        document.documentElement.dataset.theme = value.preferences.theme;
        setNotice("Настройки сохранены");
      },
    );
  }
  async function add() {
    await act(
      () =>
        api.add(
          url
            .split("\n")
            .map((s) => s.trim())
            .filter(Boolean),
        ),
      (value) => {
        update(value);
        setSelected(value.jobs.at(-1)?.id ?? "");
        setUrl("");
      },
    );
  }
  function patch<K extends keyof Preferences>(key: K, value: Preferences[K]) {
    setDraft((current) => (current ? { ...current, [key]: value } : current));
  }
  const ready = state.jobs.filter((j) => !!j.transcript).length;
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-icon">
            <AudioLines size={24} />
          </span>
          <div>
            <strong>VidBrief</strong>
            <small>Смысл остаётся с вами</small>
          </div>
        </div>
        <nav aria-label="Основная навигация">
          {[
            {
              key: "queue",
              title: "Обработка",
              icon: Layers,
              count: state.jobs.filter(
                (j) => j.status === "queued" || j.status === "running",
              ).length,
            },
            {
              key: "library",
              title: "Библиотека",
              icon: BookOpen,
              count: ready,
            },
            { key: "settings", title: "Настройки", icon: Settings2, count: 0 },
          ].map((item) => (
            <button
              key={item.key}
              className={page === item.key ? "nav-item active" : "nav-item"}
              onClick={() => setPage(item.key as typeof page)}
            >
              <item.icon size={18} />
              {item.title}
              {item.count > 0 && <span>{item.count}</span>}
            </button>
          ))}
        </nav>
        <div className="sidebar-note">
          <Sparkles size={19} />
          <strong>
            От длинного видео
            <br />к ясным мыслям
          </strong>
          <p>
            Распознавание на вашем компьютере. Обработка текста через выбранный
            сервер.
          </p>
        </div>
        <button
          className="theme-button"
          disabled={!boot || pending}
          onClick={() =>
            savePreferences({
              theme: boot?.preferences.theme === "dark" ? "light" : "dark",
            })
          }
        >
          {boot?.preferences.theme === "dark" ? (
            <Sun size={17} />
          ) : (
            <Moon size={17} />
          )}{" "}
          {boot?.preferences.theme === "dark" ? "Светлая тема" : "Тёмная тема"}
        </button>
      </aside>
      <main className="workspace">
        <header className="topbar">
          <span>
            VidBrief <ChevronRight size={14} />{" "}
            {page === "settings"
              ? "Настройки"
              : page === "library"
                ? "Библиотека"
                : "Обработка"}
          </span>
          <span className="status-dot">
            {active ? "Обрабатываем видео" : "Готово к работе"}
          </span>
        </header>
        {(error || state.warning) && (
          <div className="banner error" role="alert">
            {error || state.warning}
            <button aria-label="Закрыть сообщение" onClick={() => setError("")}>
              <X size={16} />
            </button>
          </div>
        )}
        {notice && (
          <div className="banner" role="status">
            <Check size={16} />
            {notice}
          </div>
        )}
        {!boot ? (
          <div className="loading">
            <LoaderCircle className="spin" />
            Подготавливаем приложение…
          </div>
        ) : page === "settings" && draft ? (
          <div className="settings-scroll">
            <div className="page-heading">
              <span className="eyebrow">ВАШ РАБОЧИЙ ПРОЦЕСС</span>
              <h1>Настройте под себя</h1>
              <p>Параметры применяются к следующему запуску очереди.</p>
            </div>
            <div className="settings-grid">
              <section className="settings-card">
                <h2>
                  <AudioLines size={19} /> Распознавание речи
                </h2>
                <label>
                  Модель Whisper
                  <select
                    value={draft.whisper_size}
                    onChange={(e) => patch("whisper_size", e.target.value)}
                  >
                    {["tiny", "base", "small", "medium", "large-v3"].map(
                      (v) => (
                        <option key={v}>{v}</option>
                      ),
                    )}
                  </select>
                </label>
                <p className="hint">
                  Модель загружается при первом запуске обработки и сохраняется
                  в локальном кэше. Размер зависит от выбранной модели.
                </p>
                <label>
                  Устройство
                  <select
                    value={draft.whisper_device}
                    onChange={(e) => patch("whisper_device", e.target.value)}
                  >
                    <option value="cpu">Процессор · CPU</option>
                    <option value="cuda">Видеокарта NVIDIA · CUDA</option>
                  </select>
                </label>
                <p className="hint">
                  Для CUDA нужны совместимые библиотеки NVIDIA. При ошибке
                  выберите CPU.
                </p>
                <label>
                  Язык речи
                  <input
                    placeholder="Автоопределение · ru / en"
                    value={draft.language}
                    onChange={(e) => patch("language", e.target.value)}
                  />
                </label>
                <div className="tool-state">
                  Whisper {boot.health.whisper} · FFmpeg{" "}
                  {boot.health.ffmpeg ? "доступен" : "не найден в PATH"}
                </div>
              </section>
              <section className="settings-card">
                <h2>
                  <Sparkles size={19} /> Обработка текста
                </h2>
                <label>
                  Сервер LM Studio
                  <input
                    value={draft.lmstudio_url}
                    onChange={(e) => patch("lmstudio_url", e.target.value)}
                  />
                </label>
                <button
                  className="secondary"
                  disabled={pending}
                  onClick={() =>
                    act(
                      async () => {
                        const result = await api.preferences({
                          lmstudio_url: draft.lmstudio_url,
                        });
                        setBoot(result);
                        return api.models();
                      },
                      (value) => {
                        setModels(value);
                        setNotice(
                          value.length
                            ? `Доступно моделей: ${value.length}`
                            : "Сервер не вернул модели",
                        );
                      },
                    )
                  }
                >
                  <RefreshCw size={15} />
                  Получить список моделей
                </button>
                <p className="hint">
                  Список запрашивается по кнопке. Приложение не переключает и не
                  выгружает активные модели.
                </p>
                <datalist id="models">
                  {models.map((m) => (
                    <option value={m} key={m} />
                  ))}
                </datalist>
                <label className="toggle-row">
                  <span>Делать выжимку</span>
                  <input
                    type="checkbox"
                    checked={draft.do_summary}
                    onChange={(e) => patch("do_summary", e.target.checked)}
                  />
                </label>
                <label>
                  Модель для выжимки
                  <input
                    list="models"
                    disabled={!draft.do_summary}
                    value={draft.summary_model}
                    onChange={(e) => patch("summary_model", e.target.value)}
                    placeholder="Название загруженной модели"
                  />
                </label>
                <label className="toggle-row">
                  <span>Переводить транскрипт</span>
                  <input
                    type="checkbox"
                    checked={draft.do_translate}
                    onChange={(e) => patch("do_translate", e.target.checked)}
                  />
                </label>
                <label>
                  Модель для перевода
                  <input
                    list="models"
                    disabled={!draft.do_translate}
                    value={draft.translate_model}
                    onChange={(e) => patch("translate_model", e.target.value)}
                  />
                </label>
                <label>
                  Язык перевода
                  <input
                    disabled={!draft.do_translate}
                    value={draft.target_lang}
                    onChange={(e) => patch("target_lang", e.target.value)}
                  />
                </label>
                <label>
                  Размер части текста
                  <input
                    type="number"
                    min="500"
                    max="50000"
                    value={draft.chunk_chars}
                    onChange={(e) =>
                      patch("chunk_chars", Number(e.target.value))
                    }
                  />
                </label>
                <p className="hint">
                  Символы, не токены. Выберите размер с учётом контекста вашей
                  модели.
                </p>
              </section>
              <section className="settings-card full">
                <h2>
                  <FolderOpen size={19} /> Сохранение результатов
                </h2>
                <div className="output-row">
                  <span title={boot.preferences.output}>
                    {boot.preferences.output}
                  </span>
                  <button
                    className="secondary"
                    disabled={pending}
                    onClick={() =>
                      act(
                        () => api.pickOutput(),
                        (value) => {
                          if (value) {
                            setBoot({
                              ...boot,
                              preferences: {
                                ...boot.preferences,
                                output: value,
                              },
                            });
                            patch("output", value);
                          }
                        },
                      )
                    }
                  >
                    Выбрать папку
                  </button>
                </div>
                <p className="hint">
                  Библиотека сохраняется в профиле приложения. Экспорт создаёт
                  текстовый файл в выбранной папке и не перезаписывает
                  существующие файлы.
                </p>
              </section>
            </div>
            <div className="settings-actions">
              <button
                className="primary"
                disabled={pending}
                onClick={() => savePreferences(draft)}
              >
                <Check size={17} />
                Сохранить настройки
              </button>
            </div>
          </div>
        ) : (
          <div className="studio">
            <section className="queue-panel">
              <div className="page-heading">
                <span className="eyebrow">
                  {page === "library"
                    ? "ВАШИ МАТЕРИАЛЫ"
                    : "ВИДЕО → ТЕКСТ → ИДЕИ"}
                </span>
                <h1>
                  {page === "library" ? "Всегда под рукой" : "Освободите время"}
                </h1>
                <p>
                  {page === "library"
                    ? "Транскрипты и заметки из ваших видео."
                    : "Всё важное из видео — в удобном тексте."}
                </p>
              </div>
              {page === "queue" && (
                <div className="source-card">
                  <label htmlFor="source">Ссылка на видео</label>
                  <textarea
                    id="source"
                    rows={2}
                    value={url}
                    onChange={(e) => setUrl(e.target.value)}
                    placeholder="https://… · несколько ссылок — по одной на строку"
                  />
                  <div className="source-actions">
                    <button
                      title="Вставить из буфера"
                      aria-label="Вставить из буфера"
                      disabled={pending}
                      onClick={() => act(() => api.clipboard(), setUrl)}
                    >
                      <Clipboard size={17} />
                    </button>
                    <button
                      className="secondary"
                      disabled={pending}
                      onClick={() =>
                        act(
                          () => api.pickFiles(),
                          (value) => {
                            if (value) {
                              update(value);
                              setSelected(value.jobs.at(-1)?.id ?? "");
                            }
                          },
                        )
                      }
                    >
                      <FileAudio size={16} />
                      Файлы
                    </button>
                    <button
                      className="primary"
                      disabled={pending || !url.trim()}
                      onClick={add}
                    >
                      <Plus size={17} />
                      Добавить
                    </button>
                  </div>
                </div>
              )}
              <div className="search-row">
                <Search size={16} />
                <input
                  aria-label="Поиск в очереди"
                  placeholder="Найти материал"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
                <span>{jobs.length}</span>
              </div>
              <div className="job-list">
                {jobs.length === 0 ? (
                  <div className="empty-queue">
                    <Layers size={28} />
                    <strong>
                      {page === "library"
                        ? "Здесь появятся ваши материалы"
                        : "Начните с одного видео"}
                    </strong>
                    <p>
                      {page === "library"
                        ? "Готовый транскрипт сохраняется, даже если обработка текста завершилась с ошибкой."
                        : "Добавьте ссылку или локальный файл. Результаты сохранятся в библиотеке."}
                    </p>
                  </div>
                ) : (
                  jobs.map((item) => (
                    <article
                      key={item.id}
                      className={`job-card ${job?.id === item.id ? "selected" : ""}`}
                    >
                      <button
                        className="job-select"
                        onClick={() => {
                          setSelected(item.id);
                          setLogOpen(false);
                        }}
                      >
                        <span className={`job-icon ${item.status}`}>
                          <FileAudio size={20} />
                        </span>
                        <span className="job-main">
                          <strong>{item.title}</strong>
                          <small>
                            {item.status === "running"
                              ? (names[item.phase] ?? item.phase)
                              : names[item.status]}
                            {item.duration > 0 && ` · ${time(item.duration)}`}
                          </small>
                        </span>
                      </button>
                      <div className="job-actions">
                        {["error", "cancelled"].includes(item.status) && (
                          <button
                            aria-label={`Повторить ${item.title}`}
                            disabled={pending}
                            onClick={() =>
                              act(() => api.retry(item.id), update)
                            }
                          >
                            <RefreshCw size={15} />
                          </button>
                        )}
                        {item.status !== "running" && (
                          <button
                            aria-label={`Убрать ${item.title}`}
                            disabled={pending}
                            onClick={() =>
                              act(() => api.remove(item.id), update)
                            }
                          >
                            <X size={15} />
                          </button>
                        )}
                      </div>
                      {item.status === "running" && (
                        <div className="job-progress">
                          <div style={{ width: `${item.progress}%` }} />
                        </div>
                      )}
                    </article>
                  ))
                )}
              </div>
              {page === "queue" && (
                <footer className="queue-footer">
                  <div className="run-info">
                    <span>{ready} с транскриптом</span>
                    <button
                      disabled={pending || active || !ready}
                      onClick={() => act(() => api.clear(), update)}
                    >
                      Убрать завершённые
                    </button>
                  </div>
                  <button
                    className={active ? "secondary stop" : "primary run"}
                    disabled={
                      pending ||
                      (active && state.queue_status === "stopping") ||
                      (!active &&
                        !state.jobs.some((j) => j.status === "queued"))
                    }
                    onClick={() =>
                      act(() => (active ? api.cancel() : api.start()), update)
                    }
                  >
                    {active ? <Square size={16} /> : <Play size={17} />}{" "}
                    {active ? "Остановить" : "Начать обработку"}
                  </button>
                  <div className="recipe">
                    {boot.preferences.whisper_size} ·{" "}
                    {boot.preferences.whisper_device.toUpperCase()} ·{" "}
                    {boot.preferences.do_summary ? "выжимка" : "транскрипт"}
                    {boot.preferences.do_translate ? " + перевод" : ""}
                    <button
                      onClick={() => setPage("settings")}
                      aria-label="Настроить обработку"
                    >
                      <Settings2 size={15} />
                    </button>
                  </div>
                </footer>
              )}
            </section>
            <section className="reader-panel">
              <div className="reader-heading">
                <span className="eyebrow">ПРОСТРАНСТВО ДЛЯ ЧТЕНИЯ</span>
                <h2>{job?.title ?? "Ваши идеи начинаются здесь"}</h2>
                <div className="reader-meta">
                  {job ? (
                    <>
                      <span>{job.display_url}</span>
                      {job.language && (
                        <span>
                          <Globe2 size={13} />
                          {job.language.toUpperCase()}
                        </span>
                      )}
                    </>
                  ) : (
                    <span>Транскрипт, выжимка и перевод в одном месте</span>
                  )}
                </div>
              </div>
              <div
                className="reader-tabs"
                role="tablist"
                aria-label="Результаты"
              >
                {tabs.map((tab) => (
                  <button
                    role="tab"
                    aria-selected={!logOpen && kind === tab.key}
                    className={!logOpen && kind === tab.key ? "active" : ""}
                    key={tab.key}
                    onClick={() => {
                      setKind(tab.key);
                      setLogOpen(false);
                    }}
                  >
                    {tab.title}
                    {job?.[tab.key] && <span className="ready-dot" />}
                  </button>
                ))}
                <button
                  className={logOpen ? "active log-tab" : "log-tab"}
                  onClick={() => setLogOpen(!logOpen)}
                >
                  Журнал
                </button>
              </div>
              {job?.error && (
                <div className="reader-error">
                  {job.error}
                  {job.transcript && (
                    <small>Транскрипт сохранён и доступен во вкладке.</small>
                  )}
                </div>
              )}
              <div className="reader-body">
                {logOpen ? (
                  <div className="log-lines">
                    {job?.logs.length ? (
                      job.logs.map((line, i) => <p key={i}>{line}</p>)
                    ) : (
                      <p>Сообщений пока нет.</p>
                    )}
                  </div>
                ) : job?.[kind] ? (
                  kind === "transcript" ? (
                    <div className="segments">
                      {job.segments.map((segment, i) => (
                        <div className="segment" key={i}>
                          <span>{time(segment.start)}</span>
                          <p>{segment.text}</p>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="reading-text">{job[kind]}</div>
                  )
                ) : (
                  <div className="reader-empty">
                    <span className="reader-empty-icon">
                      {active ? (
                        <LoaderCircle className="spin" size={30} />
                      ) : (
                        <Sparkles size={30} />
                      )}
                    </span>
                    <h3>
                      {job?.status === "running"
                        ? (names[job.phase] ?? "Обрабатываем видео")
                        : `Здесь появится ${kind === "summary" ? "выжимка" : kind === "transcript" ? "транскрипт" : "перевод"}`}
                    </h3>
                    <p>
                      {job?.status === "running"
                        ? job.details
                        : "Выберите материал слева. Читайте в своём темпе, копируйте и сохраняйте важное."}
                    </p>
                    {job?.transcript && kind !== "transcript" && (
                      <button
                        className="secondary"
                        onClick={() => setKind("transcript")}
                      >
                        Открыть транскрипт
                      </button>
                    )}
                  </div>
                )}
              </div>
              <footer className="reader-footer">
                <span>
                  {job?.[kind]
                    ? `${job[kind].length.toLocaleString("ru-RU")} символов`
                    : "Результаты сохраняются в библиотеке"}
                </span>
                <div>
                  <button
                    disabled={pending || !job?.[kind] || logOpen}
                    onClick={() =>
                      job &&
                      act(
                        () => api.copy(job.id, kind),
                        () => setNotice("Текст скопирован"),
                      )
                    }
                  >
                    <Copy size={16} />
                    Копировать
                  </button>
                  <button
                    disabled={pending || !job?.[kind] || logOpen}
                    onClick={() =>
                      job &&
                      act(
                        () => api.export(job.id, kind),
                        (value) => setNotice(`Сохранено: ${value}`),
                      )
                    }
                  >
                    <Download size={16} />
                    Сохранить .txt
                  </button>
                  {!!job?.outputs.length && (
                    <button
                      title="Показать последний экспорт"
                      aria-label="Показать последний экспорт"
                      onClick={() =>
                        act(() => api.reveal(job.id, job.outputs.length - 1))
                      }
                    >
                      <FolderOpen size={17} />
                    </button>
                  )}
                </div>
              </footer>
            </section>
          </div>
        )}
      </main>
    </div>
  );
}
