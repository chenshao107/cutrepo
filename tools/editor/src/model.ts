// CutRepo wire types. Timeline and layer positions use frames. Player and
// control ranges use seconds, matching Timeline.metadata and /status.
export type Span = [start: number, end: number];
export interface Timeline {
  fps: number;
  frames: number;
  ids: string[];
  segments: Span[];
}

export interface Playhead {
  version: string;
  time: number;
  start: number;
  end: number;
  object: string | null;
  layerRevision: string;
}
export interface Feedback extends Pick<Playhead, "version" | "start" | "end"> {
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
  id: string;
  name: string;
  index?: number;
  prototype: string;
  anchor: "source" | "output";
  defaults: WireStyle;
  width: number;
  height: number;
  media?: Media | null;
  animated?: boolean;
  imported?: boolean;
  component?: { name: string; fields: (Range & { id: string; label: string })[] } | null;
}
export type Motion = [dx: number, dy: number, scale: number, rotation: number, opacity: number][];
export interface Metadata {
  title: string;
  duration: number;
  fps: number;
  size: [number, number];
  canvas: [number, number];
  controls: Control[];
  layers: LayerInfo[];
  timeline: Timeline;
  chapters: [number, string][];
}
export interface LayerState {
  layerRevision: string;
  layerValues: Record<string, WireStyle>;
}
interface Progress {
  busy: boolean;
  error: string | null;
  notes: Feedback[];
  focus?: { version: string; time: number };
}
export interface ReadyStatus extends Progress, LayerState {
  version: string;
  meta: Metadata;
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
