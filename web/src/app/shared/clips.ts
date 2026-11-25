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

/** Keyframe columns of a clip not drawn yet, as the worker will draw it
 * (plan_scene: one about every 5 s) -- so nothing moves when it arrives. */
function expectedColumns(ms: number): number {
  return Math.max(1, Math.round(ms / 5000));
}

/** The document's clips with their OM images: the one drawn for exactly
 * the range a clip shows. */
export function omTilesOf(placements: Use[], derivatives: SourceDerivative[]): OmTile[] {
  const drawn = new Map<string, SourceDerivative>();
  for (const d of derivatives) {
    if (d.kind === 'om_tile') {
      drawn.set(`${d.extra['start_ms']}-${d.extra['end_ms']}`, d);
    }
  }
  return clipsOf(placements).map((clip, sceneIndex) => {
    const range = `${clip.source_start}-${clip.source_end}`;
    const picture = drawn.get(range);
    const keyframes = picture?.extra['keyframes_ms'] as number[] | undefined;
    return {
      derivativeId: picture?.id ?? `${PENDING}${range}`,
      sceneIndex,
      startMs: clip.start,
      endMs: clip.end,
      columns: picture ? Math.max(1, keyframes?.length ?? 1) : expectedColumns(clip.end - clip.start),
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
