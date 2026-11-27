import { ComponentFixture, TestBed } from '@angular/core/testing';
import { HierarchySection } from '../../core/models';
import { spiralGaps, spiralBox, spiralPoint } from '../../shared/spiral';
import { OutlinePanelComponent } from './outline-panel.component';

function section(tag_id: string, level: number, address: string, start: number, end: number, parent_index: number | null): HierarchySection {
  return { tag_id, level, level_name: level === 1 ? 'Akt' : null, address, title: `Titel ${address}`, start, end, parent_index };
}

/* Akt 1 [0, 600) with scenes 1.1 and 1.2, Akt 2 [600, 1000) with 2.1. */
const SECTIONS: HierarchySection[] = [
  section('a1', 1, '1', 0, 600, null),
  section('s11', 2, '1.1', 0, 300, 0),
  section('s12', 2, '1.2', 300, 600, 0),
  section('a2', 1, '2', 600, 1000, null),
  section('s21', 2, '2.1', 700, 1000, 3),
];

describe('OutlinePanelComponent', () => {
  let fixture: ComponentFixture<OutlinePanelComponent>;
  let el: HTMLElement;

  beforeEach(async () => {
    localStorage.removeItem('seqcarto_outline_open');
    await TestBed.configureTestingModule({ imports: [OutlinePanelComponent] }).compileComponents();
    fixture = TestBed.createComponent(OutlinePanelComponent);
    fixture.componentRef.setInput('sections', SECTIONS);
    fixture.componentRef.setInput('length', 1000);
    fixture.detectChanges();
    el = fixture.nativeElement as HTMLElement;
  });

  function rows(): HTMLElement[] {
    return [...el.querySelectorAll<HTMLElement>('.toc-row')];
  }

  it('lists the H1 headings', () => {
    expect(rows().map((r) => r.querySelector('.toc-address')!.textContent)).toEqual(['1', '2']);
  });

  it('lists every section, indented by its depth, when asked to', () => {
    fixture.componentRef.setInput('tocDepth', 9);
    fixture.detectChanges();
    expect(rows().map((r) => r.querySelector('.toc-address')!.textContent)).toEqual(['1', '1.1', '1.2', '2', '2.1']);
    expect(rows().map((r) => r.style.paddingLeft)).toEqual(['8px', '22px', '22px', '8px', '22px']);
    expect(rows()[0].querySelector('.toc-level')!.textContent).toBe('Akt');
  });

  it('offers as many levels as the outline has, and says which one is chosen', () => {
    const chosen: number[] = [];
    fixture.componentInstance.tocDepthChange.subscribe((d) => chosen.push(d));
    const select = el.querySelector<HTMLSelectElement>('.toc-depth select')!;
    expect([...select.options].map((o) => o.value)).toEqual(['1', '2']);
    select.value = '2';
    select.dispatchEvent(new Event('change'));
    expect(chosen).toEqual([2]);
    fixture.componentRef.setInput('sections', [section('x', 1, '1', 0, 10, null)]);
    fixture.detectChanges();
    expect(el.querySelector('.toc-depth')).toBeNull(); // one level: nothing to choose
  });

  it('shows the start time of each section', () => {
    fixture.componentRef.setInput('sections', [section('x', 1, '1', 3_725_000, 4_000_000, null)]);
    fixture.componentRef.setInput('length', 4_000_000);
    fixture.detectChanges();
    expect(rows()[0].querySelector('.toc-time')!.textContent).toBe('1:02:05');
  });

  it('jumps to a section, and offers nothing to edit', () => {
    const opened: HierarchySection[] = [];
    fixture.componentInstance.openSection.subscribe((o) => opened.push(o));
    rows()[1].querySelector<HTMLButtonElement>('.toc-open')!.click();
    expect(opened.map((o) => o.tag_id)).toEqual(['a2']);
    // one button per row -- the jump -- and the panel's own toggle; no fields
    expect(el.querySelectorAll('.toc-row button')).toHaveLength(2);
    expect(el.querySelectorAll('button')).toHaveLength(3);
    expect(el.querySelector('input')).toBeNull();
  });

  it('collapses as a whole and remembers it', () => {
    const toggle = () => el.querySelector<HTMLButtonElement>('.panel-toggle')!;
    expect(toggle().getAttribute('aria-expanded')).toBe('true');
    toggle().click();
    fixture.detectChanges();
    expect(toggle().getAttribute('aria-expanded')).toBe('false');
    expect(el.querySelector('.toc')).toBeNull();
    expect(el.querySelector('app-spiral-roll')).toBeNull();
    const again = TestBed.createComponent(OutlinePanelComponent);
    again.detectChanges();
    expect((again.nativeElement as HTMLElement).querySelector('app-spiral-roll')).toBeNull();
    toggle().click();
    fixture.detectChanges();
    expect(el.querySelector('.toc')).not.toBeNull();
  });

  it('marks the active section and its ancestors', () => {
    fixture.componentRef.setInput('tocDepth', 9);
    fixture.componentRef.setInput('activeTagId', 's12');
    fixture.detectChanges();
    expect(rows().map((r) => r.classList.contains('active'))).toEqual([false, false, true, false, false]);
    expect(rows().map((r) => r.classList.contains('in-chain'))).toEqual([true, false, true, false, false]);
  });

  it('marks the H1 a deeper active section lies in', () => {
    fixture.componentRef.setInput('activeTagId', 's21');
    fixture.detectChanges();
    expect(rows().map((r) => r.classList.contains('in-chain'))).toEqual([false, true]);
  });

  it('shows a hint instead of an empty table of contents', () => {
    fixture.componentRef.setInput('sections', []);
    fixture.detectChanges();
    expect(el.querySelector('.toc')).toBeNull();
    expect(el.querySelector('.outline-hint')).not.toBeNull();
  });

  describe('the roll', () => {
    it('cuts paragraphs and hierarchy into the track as spaces', () => {
      fixture.componentRef.setInput('paragraphs', [0, 300, 450]);
      fixture.detectChanges();
      const cut = [...el.querySelectorAll('mask .gap')];
      expect(cut.map((g) => Number(g.getAttribute('stroke-width')))).toEqual(spiralGaps(SECTIONS, [0, 300, 450], 1000).map((g) => g.width));
      expect(cut).toHaveLength(4); // 300, 450, 600 and 700; none at the start
      const mask = el.querySelector('mask')!.id;
      expect(el.querySelector('svg > g')!.getAttribute('mask')).toBe(`url(#${mask})`);
    });

    it('shows the precomputed picture, else the bare track', () => {
      expect(el.querySelector('image')).toBeNull();
      expect(el.querySelector('path.track')).not.toBeNull();
      fixture.componentRef.setInput('pictureUrl', '/spiral.webp');
      fixture.detectChanges();
      expect(el.querySelector('image')!.getAttribute('href')).toBe('/spiral.webp');
      expect(el.querySelector('path.track')).toBeNull();
    });

    it('names the section under the pointer, the deepest on top', () => {
      expect([...el.querySelectorAll('path.area title')].map((t) => t.textContent)[1]).toContain('1.1');
      expect(el.querySelectorAll('path.area')).toHaveLength(5);
    });

    it('puts the position ring at the playhead', () => {
      fixture.componentRef.setInput('position', 250);
      fixture.detectChanges();
      const ring = el.querySelector('circle.position')!;
      const p = spiralPoint(0.25);
      expect(Number(ring.getAttribute('cx'))).toBeCloseTo(p.x, 6);
      expect(Number(ring.getAttribute('cy'))).toBeCloseTo(p.y, 6);
    });

    it('a click on the track seeks to that position', () => {
      const seeks: number[] = [];
      fixture.componentInstance.seek.subscribe((ms) => seeks.push(ms));
      const svg = el.querySelector<SVGSVGElement>('svg.roll')!;
      // jsdom has no layout: give the roll a 512 px box; it shows its viewBox
      // (the track's box with a margin)
      svg.getBoundingClientRect = () => ({ left: 10, top: 20, width: 512, height: 512, right: 522, bottom: 532, x: 10, y: 20, toJSON: () => ({}) });
      const [x, y, width, height] = svg.getAttribute('viewBox')!.split(' ').map(Number);
      const box = { x, y, width, height };
      expect(width).toBeGreaterThan(spiralBox().width);
      const p = spiralPoint(0.42);
      svg.dispatchEvent(new MouseEvent('click', { clientX: 10 + ((p.x - box.x) / box.width) * 512, clientY: 20 + ((p.y - box.y) / box.height) * 512, bubbles: true }));
      expect(seeks).toEqual([420]);
    });
  });
});
