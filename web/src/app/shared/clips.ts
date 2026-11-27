import { OmTile, Placement, SourceDerivative } from '../core/models';

/** A clip: a range of one raw sequence, at its place in the document. */
export interface Clip {
  source: string;
  source_start: number;
  source_end: number;
  /** Sequence positions. */
  start: number;
  end: number;
}

type Use = Pick<Placement, 'source_id' | 'source_start' | 'source_end'> & { cuts?: number[] };

/** The clips of a document: its placements, cut at their cuts (as core's
 * clips.py, spec/fixtures/clips.json). */
export function clipsOf(placements: Use[]): Clip[] {
  const found: Clip[] = [];
  let cursor = 0;
  for (const p of placements) {
    const bounds = [p.source_start, ...(p.cuts ?? []), p.source_end];
    for (let i = 0; i + 1 < bounds.length; i++) {
      const start = cursor + bounds[i] - p.source_start;
      found.push({ source: p.source_id, source_start: bounds[i], source_end: bounds[i + 1], start, end: start + bounds[i + 1] - bounds[i] });
    }
    cursor += p.source_end - p.source_start;
  }
  return found;
}

/** A clip whose picture isn't there yet goes by this id. */
const PENDING = 'pending:';

export function isPending(tile: OmTile): boolean {
  return tile.derivativeId.startsWith(PENDING);
}

/** A film's keyframe column, px (workers/video omimage.py BIG_WIDTH). */
const COLUMN = 500;

/** Where a picture of a film's clip may be divided: its keyframe columns,
 * one about every 5 s (plan_scene) -- for a clip not drawn yet, as the
 * worker will draw it, so nothing moves when it arrives. */
function columnBreaks(columns: number): number[] {
  return Array.from({ length: Math.max(1, columns) + 1 }, (_, i) => i * COLUMN);
}

/** Where a picture may be divided, as it says, or by its keyframe columns
 * (pictures from before 2026-11-26 did not say). */
function breaksOf(picture: SourceDerivative): number[] {
  const breaks = picture.extra['breaks'];
  if (Array.isArray(breaks) && breaks.length > 1 && breaks.every((b, i) => typeof b === 'number' && (i === 0 || b > breaks[i - 1]))) {
    return breaks as number[];
  }
  return columnBreaks((picture.extra['keyframes_ms'] as number[] | undefined)?.length ?? 1);
}

/** A stretch of a clip's picture a line may hold: from and to as fractions
 * of the whole picture. */
export interface ClipPiece {
  index: number;
  from: number;
  to: number;
}

export function piecesOf(breaks: readonly number[]): ClipPiece[] {
  const total = breaks[breaks.length - 1] - breaks[0];
  return total > 0 ? breaks.slice(0, -1).map((b, index) => ({ index, from: (b - breaks[0]) / total, to: (breaks[index + 1] - breaks[0]) / total })) : [{ index: 0, from: 0, to: 1 }];
}

/** The piece a fraction of the picture lies in, and how far into it. */
export function pieceAt(pieces: readonly ClipPiece[], fraction: number): { index: number; within: number } {
  const piece = pieces.find((p) => fraction < p.to) ?? pieces[pieces.length - 1];
  const span = piece.to - piece.from;
  return { index: piece.index, within: span > 0 ? Math.min(1, Math.max(0, (fraction - piece.from) / span)) : 0 };
}

/** The document's clips with their OM images: the one drawn for exactly
 * the range a clip shows, of its own raw sequence. `derivatives`: of every
 * raw sequence the document shows, by its id (one list: of them all). */
export function omTilesOf(placements: Use[], derivatives: SourceDerivative[] | ReadonlyMap<string, SourceDerivative[]>): OmTile[] {
  const drawn = new Map<string, SourceDerivative>();
  const lists = Array.isArray(derivatives) ? [['', derivatives] as const] : [...derivatives.entries()];
  for (const [source, list] of lists) {
    for (const d of list) {
      if (d.kind === 'om_tile' && !d.extra['variant']) {
        drawn.set(`${source}:${d.extra['start_ms']}-${d.extra['end_ms']}`, d);
      }
    }
  }
  const seen = new Map<string, number>();
  return clipsOf(placements).map((clip, sceneIndex) => {
    const range = `${clip.source_start}-${clip.source_end}`;
    const picture = drawn.get(`${Array.isArray(derivatives) ? '' : clip.source}:${range}`);
    const derivativeId = picture?.id ?? `${PENDING}${clip.source}:${range}`;
    const repeat = seen.get(derivativeId) ?? 0;
    seen.set(derivativeId, repeat + 1);
    return {
      // a document may show the same range twice (pasted, inserted again)
      key: repeat ? `${derivativeId}#${repeat + 1}` : derivativeId,
      derivativeId,
      sceneIndex,
      startMs: clip.start,
      endMs: clip.end,
      sourceId: clip.source,
      sourceStart: clip.source_start,
      sourceEnd: clip.source_end,
      breaks: picture ? breaksOf(picture) : columnBreaks(Math.round((clip.end - clip.start) / 5000)),
    };
  });
}

/** How much of a raw sequence is used, 0..1. */
export function usedShare(ranges: [number, number][] | undefined, length: number | null): number {
  if (!ranges || !length) {
    return 0;
  }
  return Math.min(1, ranges.reduce((sum, [a, b]) => sum + (b - a), 0) / length);
}

/** "87 %"; never "0 %" for something or "100 %" for not quite all. */
export function percent(share: number): string {
  const rounded = Math.round(share * 100);
  return `${share > 0 && share < 1 ? Math.min(99, Math.max(1, rounded)) : rounded} %`;
}

/** What a clip is drawn with, as the worker reads it: the choices that
 * differ from the first option of their attribute, "a=x;b=y" in the order
 * of the attributes; "" when there are none (the clip's own picture). */
export function variantKey(chosen: Readonly<Record<string, string>> | undefined, attributes: readonly { id: string; options: [string, string][] }[]): string {
  return attributes
    .filter((a) => a.options.length > 1 && chosen?.[a.id] && chosen[a.id] !== a.options[0][0] && a.options.some(([v]) => v === chosen[a.id]))
    .map((a) => `${a.id}=${chosen![a.id]}`)
    .join(';');
}

/** The pictures drawn with other choices: "start-end|variant" -> picture. */
export function variantPictures(derivatives: SourceDerivative[]): Map<string, SourceDerivative> {
  const found = new Map<string, SourceDerivative>();
  for (const d of derivatives) {
    if (d.kind === 'om_tile' && d.extra['variant']) {
      found.set(`${d.extra['start_ms']}-${d.extra['end_ms']}|${d.extra['variant']}`, d);
    }
  }
  return found;
}

/** Where a picture may be divided (exported for pictures with a variant). */
export function pictureBreaks(picture: SourceDerivative): number[] {
  return breaksOf(picture);
}

/** The position one frame on (or back) in a film of `fps` frames per
 * second, in whole ms: inside the frame, not before it, so a seek shows it
 * (frame k begins at k * 1000 / fps, mostly no whole ms). */
export function frameStep(ms: number, fps: number, direction: 1 | -1): number {
  const frame = Math.floor((ms * fps) / 1000 + 1e-6) + direction;
  return Math.max(0, Math.ceil((frame * 1000) / fps - 1e-6));
}
