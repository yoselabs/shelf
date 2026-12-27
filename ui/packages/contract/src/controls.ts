export type RunControl =
  | { kind: "stop"; ticket: string }
  | { kind: "park"; ticket: string }
  | { kind: "resume"; ticket: string }
  | { kind: "retry"; ticket: string }
  | { kind: "steer"; ticket: string; text: string };

export interface ControlSink {
  send(control: RunControl): void;
}
