export type ProjectRole = 'owner' | 'editor' | 'reader';

export interface Project {
  id: string;
  name: string;
  archived: boolean;
  /** One's own role in it. */
  role: ProjectRole;
  /** How many of each are in it; only an empty project can be deleted. */
  documents: number;
  raw_sequences: number;
  /** What kind of sequences it holds (core/kinds.ts). */
  kind: string;
  /** Spirals of its newest raw sequences. */
  previews: (SourceDerivative & { source_id: string })[];
  /** The e-mails of its owners (the project admins). */
  owners?: string[];
}

/** What each role may, in the words the app uses. */
export const ROLE_NAMES: Record<ProjectRole, { name: string; hint: string; icon: string }> = {
  owner: { name: 'Projekt-Admin', hint: 'bearbeiten, Mitglieder und Rechte verwalten, Projekt löschen', icon: 'shield_person' },
  editor: { name: 'Bearbeiter', hint: 'lesen und schreiben: Dokumente, Videos, Gliederung', icon: 'edit' },
  reader: { name: 'Betrachter', hint: 'ansehen, abspielen, kopieren; nichts ändern', icon: 'visibility' },
};

/** The one logged in. */
export interface CurrentUser {
  id: string;
  email: string;
  is_admin: boolean;
}

/** An account, as administrators see it. */
export interface Account extends CurrentUser {
  created_at: string;
  /** In how many projects, and which it owns. */
  projects: number;
  owns: string[];
}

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
  /** As media; what it is says `kind`. */
  profile: 'video' | 'audio' | 'data';
  /** One of the kinds (core/kinds.ts); the same as its project's. */
  kind: string;
  status: SourceStatus;
  original_filename: string;
  /** In its kind's unit (ms for films). */
  length: number | null;
  /** A film's frames per second, as measured; null for other kinds and
   * for films not measured yet. */
  frame_rate?: number | null;
  checksum: string | null;
  /** Its files, each holding a stretch of it: a film has one, a symphony
   * one per movement. */
  parts: SourcePart[];
  /** In the overview of a project only the preview picture. */
  derivatives: SourceDerivative[];
  /** Overview only: the documents referring to it. Without any it can be deleted. */
  documents?: { id: string; title: string; project_id: string }[];
  /** Overview only: the parts of it documents show today. */
  used_ranges?: [number, number][];
}

export interface SourcePart {
  title: string;
  original_filename: string;
  start: number;
  end: number;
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
  /** Where it is cut into clips: positions in the raw sequence. */
  cuts: number[];
}

/** Two kinds of named styles, as in a word processor/layout program:
 * a character style ("Zeichen": how text and clips -- the words -- look)
 * and a paragraph style ("Absatz": how the paragraph is set). A
 * paragraph references one of each; a clip references a character
 * style. A local override (tag.style / feature.properties) is merged on
 * top; a null value in an override clears that key. */
export type ParagraphStyleTarget = 'paragraph' | 'character';

/** How a clip is drawn. Only the OM image exists so far. */
export type ClipView = 'om' | 'motion' | 'sonogram';

export interface CharacterAttributes {
  font?: string;
  /** Text size in pt. */
  size?: number;
  color?: string;
  /** Background color behind the text -- Google Docs' "highlight color". */
  highlightColor?: string;
  bold?: boolean;
  italic?: boolean;
  underline?: boolean;
  strikethrough?: boolean;
  /** Percent, 100 = the font's normal spacing. */
  letterSpacing?: number;
  /** Percent, 100 = a normal word space (for clips: the normal gap). */
  wordSpacing?: number;
  clipView?: ClipView;
  /** A clip's height in pt -- the clip equivalent of the text size. */
  clipSize?: number;
  /** A clip of another kind than film: what is chosen for each of its
   * kind's attributes (core/kinds.ts), e.g. {noten: 'stimmen'}; what is
   * not chosen is the first option. */
  variant?: Record<string, string>;
}

export interface ParagraphAttributes {
  align?: 'left' | 'center' | 'right' | 'justify';
  indent?: number;
  /** Extra leading between lines, in pt (text lines and clip rows). */
  lineSpacing?: number;
  /** Space before/after the paragraph, in pt. */
  spaceBefore?: number;
  spaceAfter?: number;
  /** Paragraph styles only: the character style its text uses unless the
   * paragraph names its own. */
  charStyleId?: string;
  /** Gliederungsebene: 1 = coarsest heading (e.g. Akt), 2, 3 ...; 0 or
   * unset = body text. Usually from the paragraph style (H1..H4); set
   * directly on a paragraph it overrides the style. Opens a section of
   * the outline (table of contents, roll). */
  outlineLevel?: number | null;
  /** The paragraph starts on a new page (manual page break). Direct
   * paragraph formatting only -- applying a style keeps it. */
  pageBreakBefore?: boolean | null;
}

/** A paragraph's effective look: character and paragraph attributes. */
export type TextStyleAttributes = CharacterAttributes & ParagraphAttributes;
export type ClipStyleAttributes = CharacterAttributes;


export const CHARACTER_KEYS: (keyof CharacterAttributes)[] = [
  'font', 'size', 'color', 'highlightColor', 'bold', 'italic', 'underline', 'strikethrough',
  'letterSpacing', 'wordSpacing', 'clipView', 'clipSize', 'variant',
];
export const TEXT_CHARACTER_KEYS: (keyof CharacterAttributes)[] = [
  'font', 'size', 'color', 'highlightColor', 'bold', 'italic', 'underline', 'strikethrough', 'letterSpacing', 'wordSpacing',
];
export const CLIP_CHARACTER_KEYS: (keyof CharacterAttributes)[] = ['clipView', 'clipSize', 'wordSpacing', 'variant'];
export const PARAGRAPH_KEYS: (keyof ParagraphAttributes)[] = ['align', 'indent', 'lineSpacing', 'spaceBefore', 'spaceAfter', 'outlineLevel'];

export function pickAttributes<T extends object>(attributes: T, keys: string[]): Partial<T> {
  return Object.fromEntries(
    Object.entries(attributes).filter(([k, v]) => keys.includes(k) && v !== undefined && v !== null),
  ) as Partial<T>;
}

export interface ParagraphStyle {
  id: string;
  target: ParagraphStyleTarget;
  name: string;
  attributes: TextStyleAttributes;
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
  /** Paragraph style. */
  style_id: string | null;
  /** Character style of the paragraph's text (else the paragraph style's). */
  char_style_id: string | null;
  style: TextStyleAttributes;
  /** Formatting of parts of the text: character ranges [start, end) of
   * `title` with their own text attributes on top of the paragraph's. */
  runs?: TextRun[];
}

export interface TextRun {
  start: number;
  end: number;
  style: CharacterAttributes;
}

/** The character style a paragraph's text actually uses. */
export function charStyleIdOf(tag: StructureTag, styles: ParagraphStyle[]): string | null {
  if (tag.char_style_id) {
    return tag.char_style_id;
  }
  const para = tag.style_id ? styles.find((s) => s.id === tag.style_id) : undefined;
  return para?.attributes.charStyleId ?? null;
}

/** Character style, then paragraph style, then the paragraph's own
 * override -- what the paragraph should actually look like right now. */
export function effectiveTextStyle(tag: StructureTag, styles: ParagraphStyle[]): TextStyleAttributes {
  const para = tag.style_id ? styles.find((s) => s.id === tag.style_id)?.attributes : undefined;
  const charId = charStyleIdOf(tag, styles);
  const char = charId ? styles.find((s) => s.id === charId)?.attributes : undefined;
  const { charStyleId: _link, ...paraAttrs } = para ?? {};
  return { ...pickAttributes(char ?? {}, CHARACTER_KEYS), ...paraAttrs, ...tag.style };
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

/** A clip_style Feature's look: its character style plus its override. */
export function effectiveClipStyle(
  feature: Feature | undefined,
  styles: ParagraphStyle[],
): ClipStyleAttributes {
  if (!feature) {
    return {};
  }
  const named = feature.style_id ? styles.find((s) => s.id === feature.style_id)?.attributes : undefined;
  return { ...pickAttributes(named ?? {}, CHARACTER_KEYS), ...feature.properties };
}

/** One section of the outline: opened by a heading paragraph (tag_id),
 * running until the next heading of the same or a coarser level. */
export interface HierarchySection {
  tag_id: string;
  level: number;
  /** The project's name for the level (hierarchy_profile), e.g. "Akt". */
  level_name: string | null;
  /** Structure address: "1", "1.2", "1.2.3". */
  address: string;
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

/** A document as its card in the overview shows it. */
export interface DocumentSummary {
  id: string;
  project_id: string;
  title: string;
  profile: 'video';
  length: number;
  changed_at: string | null;
  /** The raw sequences it shows, in order. */
  source_ids: string[];
  /** Positions where paragraphs start. */
  paragraphs: number[];
  hierarchy: HierarchySection[];
}

/** A document: refers to raw sequences through its placements. */
/** A stretch of a document as the clipboard holds it: its address, not its
 * content -- a revision, so what was cut stays pasteable. [start, end)
 * between clip boundaries, with the texts the selection held there. */
export interface Stretch {
  projectId: string;
  sequenceId: string;
  revisionId: string;
  start: number;
  end: number;
  tags: string[];
  /** The clip formats over it as they were when it was taken (a cut
   * deletes them from the document; formats keep no history). */
  features?: Pick<Feature, 'type' | 'start' | 'end' | 'properties' | 'style_id'>[];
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
  /** Only in answers to a change: analysis runs drawing clips' pictures. */
  picture_runs?: string[];
  /** Names of the outline levels: {"1": "Akt", "2": "Szene", ...}. */
  hierarchy_profile: Record<string, string>;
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
  /** How many outline levels the table of contents shows. */
  tocDepth: number;
}

export const PAGE_DEFAULTS: PageSetup = {
  format: 'A4',
  orientation: 'portrait',
  marginTop: 25,
  marginRight: 20,
  marginBottom: 25,
  marginLeft: 20,
  tocDepth: 1,
};

/** Portrait paper sizes in mm (width x height). */
export const PAGE_FORMAT_MM: Record<PageFormat, [number, number]> = {
  A3: [297, 420],
  A4: [210, 297],
  A5: [148, 210],
  Letter: [215.9, 279.4],
  Legal: [215.9, 355.6],
};

/** One scene's OM-image (per Bauprompt: keyframes + thumbnails + a
 * slit-scan stripe, stacked into one composite) -- the worker renders
 * one of these per detected scene; this is just the metadata needed to
 * show and seek to it. */
export interface OmTile {
  /** This clip's, unique in the document; derivativeId is its picture's,
   * shared when the document shows the same range twice. */
  key: string;
  derivativeId: string;
  sceneIndex: number;
  startMs: number;
  endMs: number;
  /** The raw sequence it shows, and the range of it. */
  sourceId: string;
  sourceStart: number;
  sourceEnd: number;
  /** Where a line may divide its picture, like a word between syllables,
   * in the picture's pixels, 0 and its width included: between a film's
   * keyframe columns, at a piece's bar lines, ... */
  breaks: number[];
}

/** GET /storage: what one's projects take up, in bytes. */
export interface StorageReport {
  disk: { total: number; free: number };
  /** Everything together, shared files counted once. */
  total: number;
  projects: { id: string; name: string; role: ProjectRole }[];
  raw_sequences: RawSequenceUsage[];
  documents: { id: string; title: string; project_id: string; versions: number }[];
}

export interface RawSequenceUsage {
  id: string;
  project_id: string;
  filename: string;
  length: number | null;
  status: SourceStatus;
  original: number;
  pictures: number;
  /** Pictures of earlier analyses and clip edits, needed by nothing. */
  leftovers: number;
  /** Another raw sequence has the same files: deleting one frees nothing. */
  shared: boolean;
  documents: { id: string; title: string; project_id: string }[];
  used_ranges: [number, number][];
}
