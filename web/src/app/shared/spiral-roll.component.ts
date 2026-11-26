import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';
import { HierarchySection } from '../core/models';
import { ROLL_GEOMETRY, SpiralGeometry, spiralBox, spiralFraction, spiralGaps, spiralPath, spiralPoint } from './spiral';

/** The same circle for every spiral (the radius stays, only the windings
 * change with the length): the box of the six-winding track. */
const TRACK = spiralBox();
/** Drawn at four fifths of the space it gets (asked for: about 20%
 * smaller everywhere), centred. */
const SHARE = 0.8;
const BOX = {
  x: TRACK.x - (TRACK.width * (1 / SHARE - 1)) / 2,
  y: TRACK.y - (TRACK.height * (1 / SHARE - 1)) / 2,
  width: TRACK.width / SHARE,
  height: TRACK.height / SHARE,
};

let instances = 0;

/** How much of the track's height marks take up. */
const MARK_SHARE = 20 / 72;

/** The Kreiskarte: the whole sequence as one track, from outside to the
 * middle, showing the source's precomputed motion image (the lower part of
 * the OM images). Paragraphs and chapters are cut into it as spaces -- a
 * paragraph's is narrow, a section's the wider the coarser it is. Same on the Atlas card and as the editor's roll. */
@Component({
  selector: 'app-spiral-roll',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <svg
      class="roll"
      [class.seekable]="seekable()"
      [attr.viewBox]="box().x + ' ' + box().y + ' ' + box().width + ' ' + box().height"
      preserveAspectRatio="none"
      role="img"
      [attr.aria-label]="label()"
      (click)="onClick($event)"
    >
      <mask [attr.id]="maskId" maskUnits="userSpaceOnUse" x="0" y="0" [attr.width]="size" [attr.height]="size">
        <rect [attr.width]="size" [attr.height]="size" fill="#fff" />
        @for (gap of gaps(); track gap.t) {
          <path class="gap" [attr.d]="gap.d" stroke="#000" [attr.stroke-width]="gap.width" />
        }
      </mask>
      <g [attr.mask]="'url(#' + maskId + ')'">
        @if (pictureUrl(); as url) {
          <image class="picture" [attr.href]="url" [attr.width]="size" [attr.height]="size" />
        } @else {
          <path class="track" [attr.d]="track()" [attr.stroke-width]="band()" />
        }
        @for (m of markPaths(); track $index) {
          <path class="mark" [class.dim]="m.dim" [attr.d]="m.d" [attr.stroke]="m.color" [attr.stroke-width]="markHeight()" />
        }
      </g>
      @if (active(); as d) {
        <path class="active" [attr.d]="d" />
      }
      @for (area of areas(); track area.index) {
        <path class="area" [attr.d]="area.d" [attr.stroke-width]="band()"><title>{{ area.label }}</title></path>
      }
      @if (positionPoint(); as p) {
        <circle class="position-halo" [attr.cx]="p.x" [attr.cy]="p.y" r="8" />
        <circle class="position" [attr.cx]="p.x" [attr.cy]="p.y" r="8" />
      }
    </svg>
  `,
  styles: `
    :host { display: block; }
    .roll { display: block; width: 100%; aspect-ratio: 1; }
    .seekable { cursor: crosshair; }
    path { fill: none; }
    .track { stroke: #c9c1b4; }
    .active { stroke: #dc2626; stroke-width: 1.8; pointer-events: none; }
    .area { stroke: transparent; }
    .mark.dim { opacity: 0.2; }
    .position-halo, .position { fill: none; pointer-events: none; }
    .position-halo { stroke: #fff; stroke-width: 4.6; opacity: 0.85; }
    .position { stroke: #dc2626; stroke-width: 2.4; }
  `,
})
export class SpiralRollComponent {
  readonly sections = input<HierarchySection[]>([]);
  /** Positions where paragraphs start. */
  readonly paragraphs = input<number[]>([]);
  /** Sequence length in its own unit (ms for video). */
  readonly length = input(0);
  readonly pictureUrl = input<string | null>(null);
  readonly label = input('');
  /** The playhead; null shows none (Atlas). */
  readonly position = input<number | null>(null);
  /** The section to underline, by index. */
  readonly activeIndex = input(-1);
  readonly sectionLabel = input<(s: HierarchySection) => string>((s) => `${s.address} ${s.title}`);
  /** Stretches marked in colour along the outer edge of the track. */
  readonly marks = input<{ start: number; end: number; color: string; dim?: boolean }[]>([]);
  readonly seekable = input(false);
  /** What the picture was rendered with (spiralPicture); without one, the
   * track of six windings. */
  readonly geometry = input<SpiralGeometry | null>(null);
  protected readonly g = computed(() => this.geometry() ?? ROLL_GEOMETRY);
  readonly seek = output<number>();

  protected readonly size = ROLL_GEOMETRY.size;
  protected readonly box = (): typeof BOX => BOX;
  protected readonly band = computed(() => this.g().band);
  protected readonly track = computed(() => spiralPath(0, 1, 0, this.g()));
  protected readonly maskId = `roll-gaps-${++instances}`;

  protected readonly gaps = computed(() => spiralGaps(this.sections(), this.paragraphs(), this.length(), this.g()));
  protected readonly positionPoint = computed(() => {
    const at = this.position();
    return at === null ? null : spiralPoint(this.fraction(at), 0, this.g());
  });
  protected readonly active = computed(() => {
    const s = this.sections()[this.activeIndex()];
    const edge = this.g().band / 2 + 0.9;
    return s && s.end > s.start ? spiralPath(this.fraction(s.start), this.fraction(s.end), edge, this.g()) : null;
  });
  /** Invisible, on top: name the section under the pointer. In reading
   * order, so the deepest one wins. */
  protected readonly areas = computed(() =>
    this.seekable()
      ? this.sections()
          .map((s, index) => ({ s, index }))
          .filter(({ s }) => s.end > s.start)
          .map(({ s, index }) => ({ index, d: spiralPath(this.fraction(s.start), this.fraction(s.end), 0, this.g()), label: this.sectionLabel()(s) }))
      : [],
  );

  protected readonly markHeight = computed(() => this.g().band * MARK_SHARE);
  protected readonly markPaths = computed(() => {
    const outwards = (this.g().band * (1 - MARK_SHARE)) / 2;
    return this.marks().map((m) => ({ d: spiralPath(this.fraction(m.start), this.fraction(m.end), outwards, this.g()), color: m.color, dim: m.dim }));
  });

  private fraction(at: number): number {
    const length = this.length();
    return length > 0 ? Math.min(1, Math.max(0, at / length)) : 0;
  }

  protected onClick(event: MouseEvent): void {
    const box = (event.currentTarget as SVGSVGElement).getBoundingClientRect();
    if (!this.seekable() || box.width <= 0 || this.length() <= 0) {
      return;
    }
    const view = this.box();
    const x = view.x + ((event.clientX - box.left) / box.width) * view.width;
    const y = view.y + ((event.clientY - box.top) / box.height) * view.height;
    this.seek.emit(Math.round(spiralFraction(x, y, this.g()) * this.length()));
  }
}
