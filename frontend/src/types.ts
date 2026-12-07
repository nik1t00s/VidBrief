export type Kind = "transcript" | "summary" | "translation";
export type Status = "queued" | "running" | "success" | "error" | "cancelled";
export interface Segment {
  start: number;
  end: number;
  text: string;
}
export interface Job {
  id: string;
  title: string;
  display_url: string;
  local: boolean;
  status: Status;
  phase: string;
  progress: number;
  details: string;
  error: string;
  logs: string[];
  transcript: string;
  summary: string;
  translation: string;
  segments: Segment[];
  language: string;
  duration: number;
  outputs: string[];
}
export interface Snapshot {
  revision: number;
  jobs: Job[];
  queue_status: string;
  warning: string;
}
export interface Preferences {
  theme: "light" | "dark";
  output: string;
  whisper_size: string;
  whisper_device: string;
  language: string;
  lmstudio_url: string;
  summary_model: string;
  translate_model: string;
  do_summary: boolean;
  do_translate: boolean;
  target_lang: string;
  chunk_chars: number;
}
export interface Bootstrap {
  preferences: Preferences;
  snapshot: Snapshot;
  health: { ffmpeg: boolean; whisper: string; bundled: boolean };
}
declare global {
  interface Window {
    vidbrief: {
      bootstrap(): Promise<Bootstrap>;
      preferences(patch: Partial<Preferences>): Promise<Bootstrap>;
      clipboard(): Promise<string>;
      pickOutput(): Promise<string | null>;
      pickFiles(): Promise<Snapshot | null>;
      add(sources: string[]): Promise<Snapshot>;
      start(): Promise<Snapshot>;
      cancel(): Promise<Snapshot>;
      retry(id: string): Promise<Snapshot>;
      remove(id: string): Promise<Snapshot>;
      clear(): Promise<Snapshot>;
      models(): Promise<string[]>;
      export(id: string, kind: Kind): Promise<string>;
      copy(id: string, kind: Kind): Promise<boolean>;
      reveal(id: string, index?: number): Promise<boolean>;
      openOutput(): Promise<boolean>;
      onState(fn: (value: Snapshot) => void): () => void;
      onError(fn: (message: string) => void): () => void;
    };
  }
}
