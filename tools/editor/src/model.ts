// CutRepo wire types. Timeline and layer positions use frames. Player and
// control ranges use seconds, matching Timeline.metadata and /status.
export type Span = [start: number, end: number];
export interface Timeline {
  fps: number;
  frames: number;
  ids: string[];
  segments: Span[];
  bindings: Record<string, number>[];
  owners: (string | null)[];
  shots?: { id: string; path: string; offset: number; end: number; first: number; available?: number; crop?: [number, number, number, number]; size?: Span }[];
}

export interface Playhead {
  version: string;
  time: number;
  start: number;
  end: number;
  object: string | null;
  layerRevision: string;
}
export interface NoteAnchor extends Playhead {
  scope: "point" | "range";
  cue?: string;
}
export interface Feedback extends Pick<Playhead, "version" | "time" | "start" | "end"> {
  scope?: NoteAnchor["scope"];
  cue?: string;
  object?: string;
  layerRevision?: string | null;
  id: string;
  text: string;
}
export interface ObjectInfo {
  id: string;
  name: string;
  start: number;
  end: number | null;
  at?: number | null;
  spans?: Span[];
}
type Field<T> = { value: T; default: T };
interface Range {
  min: number;
  max: number;
  step: number;
}
export type Control = {
  id: string;
  label: string;
  group: string;
  at: number | null;
  object: ObjectInfo;
} & (
  | ({ kind: "toggle" } & Field<boolean>)
  | ({ kind: "slider" | "number" } & Range & Field<number>)
  | ({ kind: "color" } & Field<string>)
  | ({ kind: "select"; options: string[] } & Field<string>)
  | ({ kind: "source"; language: string } & Field<string>)
);

export type Sources = Record<string, string>;
export interface AudioStyle {
  start: number;
  end: number;
  in_point: number;
  locked: boolean;
  volume: number;
  muted: boolean;
  fade_in: number;
  fade_out: number;
  sources?: never;
  params?: never;
}
export interface AudioInfo {
  kind: "audio";
  id: string;
  name: string;
  path: string;
  prototype: string;
  anchor: "source" | "output" | "clip";
  parent?: string;
  groupHidden?: boolean;
  clipId?: string;
  clipOffset?: number;
  defaults: AudioStyle;
  media: { first: number; stop: number; still?: false };
  peaks?: number[];
}
export interface LayerStyle {
  start: number;
  end: number;
  x: number;
  y: number;
  scale: number;
  rotation: number;
  opacity: number;
  z: number;
  visible: boolean;
  locked: boolean;
  in_point?: number;
  sources?: Sources;
  params?: Record<string, number>;
}
export type WireStyle = LayerStyle & { texts?: Sources };
export interface SourceField {
  key: string;
  hint: string;
  language: string | null;
}
export interface Media {
  first: number;
  stop: number;
  width: number;
  height: number;
  grid: number;
  live?: boolean;
  still?: boolean;
  cues?: number[];
  fields?: Record<number, SourceField>;
  gaps?: number[];
  language?: string;
  // Older running preview services still send these two properties.
  markup?: string;
  html?: boolean;
}
export interface LayerInfo {
  kind?: "layer";
  id: string;
  name: string;
  index?: number;
  prototype: string;
  anchor: "source" | "output" | "clip";
  parent?: string;
  groupHidden?: boolean;
  clipId?: string;
  clipOffset?: number;
  defaults: WireStyle;
  width: number;
  height: number;
  media?: Media | null;
  animated?: boolean;
  imported?: boolean;
  component?: { name: string; fields: (Range & { id: string; label: string })[] } | null;
}
export type Motion = [dx: number, dy: number, scale: number, rotation: number, opacity: number][];
export interface ProjectSettings {
  width: number;
  height: number;
  fps: number;
  background: string;
  preview_height: number;
  preset: "delivery" | "review" | "lossless";
  crf: number;
}
export interface Metadata {
  deliveries?: Record<string, { preset: string; size?: number[]; start: number; end?: number; cover?: number }>;
  candidates?: Record<string, import("./candidates").Idea>;
  settingsDefaults: ProjectSettings;
  title: string;
  duration: number;
  fps: number;
  size: [number, number];
  canvas: [number, number];
  controls: Control[];
  objectGroups?: Record<string, { name: string; members: string[]; hidden: boolean; scripted: boolean; volume?: number; muted?: boolean }>;
  layers: LayerInfo[];
  audio?: AudioInfo[];
  audioClock?: { rate: number; block: number };
  timeline: Timeline;
  chapters: [number, string][];
}
export interface LayerState {
  layerRevision: string;
  layerValues: Record<string, WireStyle | AudioStyle>;
}
export interface LiveCut {
  id: string;
  revision: string;
  timeline: Timeline;
  background: string;
  runs: { shot: number | null; first: number; count: number }[] | null;
}
export interface OperationHistory {
  current: number | null;
  entries: { id: number; label: string; time: number }[];
  boundary?: boolean;
}
interface Progress {
  history?: OperationHistory;
  historyError?: string;
  cut?: LiveCut;
  undoCut?: boolean;
  preview: { mode: "auto" | "manual"; paused: boolean; remaining: number; stale: boolean };
  busy: boolean;
  error: string | null;
  notes: Feedback[];
  projectPath: string;
  focus?: { version: string; time: number };
}
export interface ReadyStatus extends Progress, LayerState {
  version: string;
  meta: Metadata;
  settings: ProjectSettings;
  fpsLocked: boolean;
  delivery?: { busy: boolean; file?: string; error?: string; active?: string;
    results?: { name: string; file?: string; cover?: string; error?: string }[] };
  motion?: Record<string, Motion>;
  layerError?: false;
}
export type Status =
  | ReadyStatus
  | (Progress & { version?: undefined })
  | (Progress & { version: string; layerError: true });
export interface Player {
  video: HTMLVideoElement;
  current: () => Playhead;
}
export interface Inspector extends Player {
  seek: (seconds: number) => void;
  changed: () => void;
}
