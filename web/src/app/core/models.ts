export interface Project {
  id: string;
  name: string;
  archived: boolean;
}

export type ProjectRole = 'owner' | 'editor' | 'reader';

export interface ProjectMember {
  user_id: string;
  email: string;
  role: ProjectRole;
}

export type SourceStatus = 'uploaded' | 'validating' | 'ready' | 'invalid';
export type DerivativeKind = 'proxy' | 'frame_timestamps' | 'stripe_tile' | 'om_tile' | 'icon';

export interface SourceDerivative {
  id: string;
  kind: DerivativeKind;
  url: string;
  extra: Record<string, unknown>;
}

export interface SourceAsset {
  id: string;
  project_id: string;
  profile: 'video';
  status: SourceStatus;
  original_filename: string;
  length: number | null;
  checksum: string | null;
  derivatives: SourceDerivative[];
}

export type AnalysisStatus = 'waiting' | 'running' | 'ready' | 'with_notes' | 'failed' | 'cancelled';

export interface Suggestion {
  id: string;
  kind: string;
  position: number;
  confidence: number | null;
  confirmed: boolean;
}

export interface AnalysisRun {
  id: string;
  source_id: string;
  kind: string;
  status: AnalysisStatus;
  progress: number;
  error: string | null;
  suggestions: Suggestion[];
}

export interface Placement {
  id: string;
  source_id: string;
  source_start: number;
  source_end: number;
}

/** Named, reusable formatting preset for a paragraph of text or of
 * clips -- a tag's/feature's own `style` is a local override merged on
 * top of whichever named style it references (merge is shallow; a null
 * value in an override clears that key back to the style's own value). */
export type ParagraphStyleTarget = 'text' | 'clip';

export interface TextStyleAttributes {
  /** Space before/after the paragraph, in points. */
  spaceBefore?: number;
  spaceAfter?: number;
  font?: string;
  size?: number;
  color?: string;
  /** Background color behind the text -- Google Docs' "highlight color". */
  highlightColor?: string;
  bold?: boolean;
  italic?: boolean;
  underline?: boolean;
  strikethrough?: boolean;
  align?: 'left' | 'center' | 'right' | 'justify';
  indent?: number;
  /** Extra leading between wrapped lines, in points -- same field name
   * and unit as ClipStyleAttributes.lineSpacing below: "Zeilenabstand
   * ist das gleiche für Clips und Text-Paragraphen, wir geben das in
   * Punkten an" (found live). An absolute pt value, not a multiplier of
   * font size -- for text this sets line-height directly; a clip line's
   * spacing comes from margin instead (line-height has no effect once a
   * clip's own fixed px height already exceeds it), see sizeForTile's
   * sibling lineSpacingPxForTile. */
  lineSpacing?: number;
  letterSpacing?: number;
  wordSpacing?: number;
}

export interface ClipStyleAttributes {
  /** The clip tile's rendered height, in the same kind of unit as a
   * font's pt size (not a multiplier of some base height) -- the actual
   * equivalent-to-pt dial the clip-formatting spec called for. Default
   * tiles render at 42. */
  size?: number;
  indent?: number;
  lineSpacing?: number;
  clipStyle?: string;
  /** The gap strip's width in px between this clip and the next --
   * found live to default far too wide (14px fixed); a paragraph's own
   * clip-spacing attribute, same idea as letterSpacing/wordSpacing for
   * text. */
  clipSpacing?: number;
}

export interface ParagraphStyle {
  id: string;
  target: ParagraphStyleTarget;
  name: string;
  attributes: TextStyleAttributes & ClipStyleAttributes;
}

export interface StructureTag {
  id: string;
  at: number;
  /** Order among tags at the same position -- several paragraphs (empty
   * or text-only lines) can start at one position. */
  ordinal: number;
  level: number;
  title: string;
  origin: string;
  style_id: string | null;
  style: TextStyleAttributes;
}

/** Merges a tag's referenced named style (if any) with its own local
 * override -- what the paragraph should actually look like right now. */
export function effectiveTextStyle(
  tag: StructureTag,
  styles: ParagraphStyle[],
): TextStyleAttributes {
  const named = tag.style_id ? styles.find((s) => s.id === tag.style_id)?.attributes : undefined;
  return { ...(named ?? {}), ...tag.style };
}

export interface Feature {
  id: string;
  type: string;
  start: number;
  end: number | null;
  properties: ClipStyleAttributes;
  style_id: string | null;
  origin: string;
}

/** Same merge as effectiveTextStyle, for a clip_style Feature. */
export function effectiveClipStyle(
  feature: Feature | undefined,
  styles: ParagraphStyle[],
): ClipStyleAttributes {
  if (!feature) {
    return {};
  }
  const named = feature.style_id ? styles.find((s) => s.id === feature.style_id)?.attributes : undefined;
  return { ...(named ?? {}), ...feature.properties };
}

export interface HierarchySection {
  tag_id: string;
  level: number;
  title: string;
  start: number;
  end: number;
  parent_index: number | null;
}

export interface SequenceRevision {
  id: string;
  sequence_id: string;
  parent_revision_id: string | null;
  length: number;
  placements: Placement[];
  tags: StructureTag[];
  hierarchy: HierarchySection[];
}

export interface Sequence {
  id: string;
  project_id: string;
  title: string;
  profile: 'video';
  current_revision_id: string | null;
  current_revision: SequenceRevision | null;
  styles: ParagraphStyle[];
  features: Feature[];
  /** Page layout; missing keys fall back to PAGE_DEFAULTS. */
  page: Partial<PageSetup>;
}

export type PageFormat = 'A3' | 'A4' | 'A5' | 'Letter' | 'Legal';

/** The document's page: paper size, orientation and margins (mm). */
export interface PageSetup {
  format: PageFormat;
  orientation: 'portrait' | 'landscape';
  marginTop: number;
  marginRight: number;
  marginBottom: number;
  marginLeft: number;
}

export const PAGE_DEFAULTS: PageSetup = {
  format: 'A4',
  orientation: 'portrait',
  marginTop: 25,
  marginRight: 20,
  marginBottom: 25,
  marginLeft: 20,
};

/** Portrait paper sizes in mm (width x height). */
export const PAGE_FORMAT_MM: Record<PageFormat, [number, number]> = {
  A3: [297, 420],
  A4: [210, 297],
  A5: [148, 210],
  Letter: [215.9, 279.4],
  Legal: [215.9, 355.6],
};

/** The Atlas card's icon: one precomputed spiral render per source, built
 * by the worker from the real slit-scan data -- never computed live. */
export function iconDerivativeId(derivatives: SourceDerivative[]): string | null {
  return derivatives.find((d) => d.kind === 'icon')?.id ?? null;
}

/** One scene's OM-image (per Bauprompt: keyframes + thumbnails + a
 * slit-scan stripe, stacked into one composite) -- the worker renders
 * one of these per detected scene; this is just the metadata needed to
 * show and seek to it. */
export interface OmTile {
  derivativeId: string;
  sceneIndex: number;
  startMs: number;
  endMs: number;
  /** Keyframe columns side by side in the OM image -- the points where a
   * clip can be divided across a line break, like syllables of a word. */
  columns: number;
}

export function omTilesFromDerivatives(derivatives: SourceDerivative[]): OmTile[] {
  return derivatives
    .filter((d) => d.kind === 'om_tile')
    .map((d) => ({
      derivativeId: d.id,
      sceneIndex: d.extra['scene_index'] as number,
      startMs: d.extra['start_ms'] as number,
      endMs: d.extra['end_ms'] as number,
      columns: Math.max(1, ((d.extra['keyframes_ms'] as number[] | undefined) ?? []).length),
    }))
    .sort((a, b) => a.startMs - b.startMs);
}
