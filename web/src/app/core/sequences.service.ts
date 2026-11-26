import { HttpClient } from '@angular/common/http';
import { Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { API_BASE } from './api-base';
import { ClipStyleAttributes, DocumentSummary, Feature, PageSetup, ParagraphStyle, ParagraphStyleTarget, Sequence, Stretch, TextRun, TextStyleAttributes } from './models';

@Injectable({ providedIn: 'root' })
export class SequencesService {
  constructor(private readonly http: HttpClient) {}

  list(projectId: string): Promise<DocumentSummary[]> {
    return firstValueFrom(this.http.get<DocumentSummary[]>(`${API_BASE}/projects/${projectId}/sequences`));
  }

  get(sequenceId: string): Promise<Sequence> {
    return firstValueFrom(this.http.get<Sequence>(`${API_BASE}/sequences/${sequenceId}`));
  }

  createFromSource(projectId: string, title: string, sourceId: string): Promise<Sequence> {
    return firstValueFrom(
      this.http.post<Sequence>(`${API_BASE}/projects/${projectId}/sequences`, { title, source_id: sourceId }),
    );
  }

  /** The raw sequence as the automatic analysis suggests it: cut into
   * clips where the analysis cuts. Not analysed yet, it is analysed first
   * and the document made at the end (null). */
  async createDefault(sourceId: string): Promise<Sequence | null> {
    const answer = await firstValueFrom(this.http.post<Sequence | { analysis_run_id: string }>(`${API_BASE}/sources/${sourceId}/default-document`, {}));
    return 'id' in answer ? answer : null;
  }

  /** Cuts the clip at a position in two -- in this document only. */
  splitClip(sequenceId: string, expectedRevisionId: string, at: number): Promise<Sequence> {
    return firstValueFrom(this.http.post<Sequence>(`${API_BASE}/sequences/${sequenceId}/clips/split`, { expected_revision_id: expectedRevisionId, at }));
  }

  /** Joins the two clips meeting at a position. */
  joinClips(sequenceId: string, expectedRevisionId: string, at: number): Promise<Sequence> {
    return firstValueFrom(this.http.post<Sequence>(`${API_BASE}/sequences/${sequenceId}/clips/join`, { expected_revision_id: expectedRevisionId, at }));
  }

  /** Puts a whole raw sequence -- of any kind, from any of one's projects --
   * into the document at a position, as a paragraph of its own. */
  insertRawSequence(sequenceId: string, expectedRevisionId: string, at: number, ordinal: number | null, sourceId: string): Promise<Sequence> {
    return firstValueFrom(this.http.post<Sequence>(`${API_BASE}/sequences/${sequenceId}/placements`, { expected_revision_id: expectedRevisionId, at, ordinal, source_id: sourceId }));
  }

  /** A stretch of a document (this one or another, any project) put in at
   * `at`, after the texts there before `ordinal`. */
  pasteStretch(sequenceId: string, expectedRevisionId: string, at: number, ordinal: number | null, from: Stretch): Promise<Sequence> {
    return firstValueFrom(
      this.http.post<Sequence>(`${API_BASE}/sequences/${sequenceId}/range/paste`, {
        expected_revision_id: expectedRevisionId, at, ordinal,
        from: { sequence_id: from.sequenceId, revision_id: from.revisionId, start: from.start, end: from.end, tags: from.tags, features: from.features ?? [] },
      }),
    );
  }

  /** Takes [start, end) out, with the texts `tags` names. */
  deleteStretch(sequenceId: string, expectedRevisionId: string, start: number, end: number, tags: string[]): Promise<Sequence> {
    return firstValueFrom(
      this.http.post<Sequence>(`${API_BASE}/sequences/${sequenceId}/range/delete`, { expected_revision_id: expectedRevisionId, start, end, tags }),
    );
  }

  /** Has the pictures drawn this document's clips lack; the runs to wait for.
   * `variants`: clips drawn with other choices, [source start, source end, variant, raw sequence]. */
  async orderPictures(sequenceId: string, variants: [number, number, string, string][] = []): Promise<string[]> {
    return (await firstValueFrom(this.http.post<{ picture_runs: string[] }>(`${API_BASE}/sequences/${sequenceId}/clips/pictures`, { variants }))).picture_runs;
  }

  /** A second document with the same content, in the same project. */
  copy(sequenceId: string, title: string): Promise<Sequence> {
    return firstValueFrom(this.http.post<Sequence>(`${API_BASE}/sequences/${sequenceId}/copy`, { title }));
  }

  /** The document with its history; the raw sequences stay. */
  delete(sequenceId: string): Promise<void> {
    return firstValueFrom(this.http.delete<void>(`${API_BASE}/sequences/${sequenceId}`));
  }

  /** The sequence's own leading title -- editable in place like any other
   * text, not just a one-time creation field. */
  updateSequence(
    sequenceId: string,
    changes: {
      title?: string;
      page?: Partial<Record<keyof PageSetup, PageSetup[keyof PageSetup] | null>>;
      hierarchy_profile?: Record<string, string | null>;
    },
  ): Promise<Sequence> {
    return firstValueFrom(this.http.patch<Sequence>(`${API_BASE}/sequences/${sequenceId}`, changes));
  }

  addTag(
    sequenceId: string,
    expectedRevisionId: string,
    at: number,
    title: string,
    level = 1,
    styleId: string | null = null,
    ordinal: number | null = null,
    runs: TextRun[] = [],
    style: TextStyleAttributes = {},
  ): Promise<Sequence> {
    return firstValueFrom(
      this.http.post<Sequence>(`${API_BASE}/sequences/${sequenceId}/tags`, {
        expected_revision_id: expectedRevisionId,
        at,
        level,
        title,
        style_id: styleId,
        ...(ordinal === null ? {} : { ordinal }),
        ...(runs.length ? { runs } : {}),
        ...(Object.keys(style).length ? { style } : {}),
      }),
    );
  }

  /** Updates whichever of at/title/level/style/style_id is given, leaving
   * the rest of the tag untouched -- the same endpoint backs a
   * reposition, an inline title rename, a promote/demote between heading
   * and fine cut, a local formatting override, and a style re-assignment,
   * since all of these are just "this tag, with one field changed". */
  updateTag(
    sequenceId: string,
    expectedRevisionId: string,
    tagId: string,
    changes: {
      at?: number;
      ordinal?: number;
      title?: string;
      level?: number;
      style?: TextStyleAttributes;
      runs?: TextRun[];
      style_id?: string | null;
      char_style_id?: string | null;
    },
  ): Promise<Sequence> {
    return firstValueFrom(
      this.http.patch<Sequence>(`${API_BASE}/sequences/${sequenceId}/tags/${tagId}`, {
        expected_revision_id: expectedRevisionId,
        ...changes,
      }),
    );
  }

  deleteTag(sequenceId: string, expectedRevisionId: string, tagId: string): Promise<Sequence> {
    return firstValueFrom(
      this.http.request<Sequence>('DELETE', `${API_BASE}/sequences/${sequenceId}/tags/${tagId}`, {
        body: { expected_revision_id: expectedRevisionId },
      }),
    );
  }

  /** Undo/redo: makes an earlier revision's content current again, as a
   * new revision on top of the current one. */
  revert(sequenceId: string, expectedRevisionId: string, revisionId: string): Promise<Sequence> {
    return firstValueFrom(
      this.http.post<Sequence>(`${API_BASE}/sequences/${sequenceId}/revert`, {
        expected_revision_id: expectedRevisionId,
        revision_id: revisionId,
      }),
    );
  }

  adoptSuggestions(sequenceId: string, expectedRevisionId: string, analysisRunId: string): Promise<Sequence> {
    return firstValueFrom(
      this.http.post<Sequence>(`${API_BASE}/sequences/${sequenceId}/tags/from-suggestions`, {
        expected_revision_id: expectedRevisionId,
        analysis_run_id: analysisRunId,
      }),
    );
  }

  listStyles(sequenceId: string, target?: ParagraphStyleTarget): Promise<ParagraphStyle[]> {
    const url = `${API_BASE}/sequences/${sequenceId}/styles${target ? `?target=${target}` : ''}`;
    return firstValueFrom(this.http.get<ParagraphStyle[]>(url));
  }

  createStyle(
    sequenceId: string,
    target: ParagraphStyleTarget,
    name: string,
    attributes: TextStyleAttributes = {},
  ): Promise<ParagraphStyle> {
    return firstValueFrom(
      this.http.post<ParagraphStyle>(`${API_BASE}/sequences/${sequenceId}/styles`, { target, name, attributes }),
    );
  }

  /** Also how "apply current formatting to the style" works: the caller
   * passes the paragraph's current effective (already-merged) attributes
   * as `attributes` here, which the backend merges into the shared style
   * -- every other paragraph referencing it picks up the change at once. */
  updateStyle(
    sequenceId: string,
    styleId: string,
    changes: { name?: string; attributes?: TextStyleAttributes },
  ): Promise<ParagraphStyle> {
    return firstValueFrom(
      this.http.patch<ParagraphStyle>(`${API_BASE}/sequences/${sequenceId}/styles/${styleId}`, changes),
    );
  }

  deleteStyle(sequenceId: string, styleId: string): Promise<void> {
    return firstValueFrom(this.http.delete<void>(`${API_BASE}/sequences/${sequenceId}/styles/${styleId}`));
  }

  createFeature(
    sequenceId: string,
    type: string,
    start: number,
    end: number | null,
    properties: ClipStyleAttributes = {},
    styleId: string | null = null,
  ): Promise<Feature> {
    return firstValueFrom(
      this.http.post<Feature>(`${API_BASE}/sequences/${sequenceId}/features`, {
        type,
        start,
        end,
        properties,
        style_id: styleId,
      }),
    );
  }

  updateFeature(
    sequenceId: string,
    featureId: string,
    changes: { start?: number; end?: number | null; properties?: ClipStyleAttributes; style_id?: string | null },
  ): Promise<Feature> {
    return firstValueFrom(
      this.http.patch<Feature>(`${API_BASE}/sequences/${sequenceId}/features/${featureId}`, changes),
    );
  }

  deleteFeature(sequenceId: string, featureId: string): Promise<void> {
    return firstValueFrom(this.http.delete<void>(`${API_BASE}/sequences/${sequenceId}/features/${featureId}`));
  }
}
