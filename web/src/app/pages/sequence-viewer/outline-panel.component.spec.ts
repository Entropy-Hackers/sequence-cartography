import { ComponentFixture, TestBed } from '@angular/core/testing';
import { HierarchySection } from '../../core/models';
import { ROLL_GEOMETRY, spiralGaps, spiralPoint } from '../../shared/spiral';
import { OutlinePanelComponent, SectionAction } from './outline-panel.component';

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

  function actionButton(row: number, action: SectionAction): HTMLButtonElement {
    const order: SectionAction[] = ['promote', 'demote', 'earlier', 'later', 'merge'];
    return rows()[row].querySelectorAll<HTMLButtonElement>('.toc-actions button')[order.indexOf(action)];
  }

  it('lists every section, indented by its depth', () => {
    expect(rows().map((r) => r.querySelector('.toc-address')!.textContent)).toEqual(['1', '1.1', '1.2', '2', '2.1']);
    expect(rows().map((r) => r.style.paddingLeft)).toEqual(['8px', '22px', '22px', '8px', '22px']);
    expect(rows()[0].querySelector('.toc-level')!.textContent).toBe('Akt');
  });

  it('shows the start time of each section', () => {
    fixture.componentRef.setInput('sections', [section('x', 1, '1', 3_725_000, 4_000_000, null)]);
    fixture.componentRef.setInput('length', 4_000_000);
    fixture.detectChanges();
    expect(rows()[0].querySelector('.toc-time')!.textContent).toBe('1:02:05');
  });

  it('merge needs a previous sibling under the same parent', () => {
    expect([0, 1, 2, 3, 4].map((i) => actionButton(i, 'merge').disabled)).toEqual([true, true, false, false, true]);
  });

  it('cannot promote level 1', () => {
    expect(actionButton(0, 'promote').disabled).toBe(true);
    expect(actionButton(1, 'promote').disabled).toBe(false);
  });

  it('reports an action with its section, and opening a section', () => {
    const actions: { action: SectionAction; section: HierarchySection }[] = [];
    const opened: HierarchySection[] = [];
    fixture.componentInstance.sectionAction.subscribe((a) => actions.push(a));
    fixture.componentInstance.openSection.subscribe((s) => opened.push(s));

    actionButton(2, 'merge').click();
    actionButton(4, 'later').click();
    rows()[3].querySelector<HTMLButtonElement>('.toc-open')!.click();

    expect(actions.map((a) => [a.action, a.section.tag_id])).toEqual([
      ['merge', 's12'],
      ['later', 's21'],
    ]);
    expect(opened.map((s) => s.tag_id)).toEqual(['a2']);
  });

  it('marks the active section and its ancestors', () => {
    fixture.componentRef.setInput('activeTagId', 's12');
    fixture.detectChanges();
    expect(rows().map((r) => r.classList.contains('active'))).toEqual([false, false, true, false, false]);
    expect(rows().map((r) => r.classList.contains('in-chain'))).toEqual([true, false, true, false, false]);
  });

  it('has no actions when read-only', () => {
    fixture.componentRef.setInput('editable', false);
    fixture.detectChanges();
    expect(el.querySelector('.toc-actions')).toBeNull();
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
      // jsdom has no layout: give the roll a 512 px box (2x the viewBox).
      svg.getBoundingClientRect = () => ({ left: 10, top: 20, width: 512, height: 512, right: 522, bottom: 532, x: 10, y: 20, toJSON: () => ({}) });
      const scale = 512 / ROLL_GEOMETRY.size;
      const p = spiralPoint(0.42);
      svg.dispatchEvent(new MouseEvent('click', { clientX: 10 + p.x * scale, clientY: 20 + p.y * scale, bubbles: true }));
      expect(seeks).toEqual([420]);
    });
  });

  describe('level names', () => {
    function open(): void {
      el.querySelector<HTMLButtonElement>('.names-toggle')!.click();
      fixture.detectChanges();
    }

    it('offers the levels in use plus at least H1–H4', () => {
      open();
      expect([...el.querySelectorAll('.names label span')].map((s) => s.textContent)).toEqual(['H1', 'H2', 'H3', 'H4']);
      fixture.componentRef.setInput('sections', [section('d', 6, '1', 0, 10, null)]);
      fixture.detectChanges();
      expect(el.querySelectorAll('.names label')).toHaveLength(7);
    });

    it('reports a changed name, not an unchanged one', () => {
      fixture.componentRef.setInput('levelNames', { '1': 'Akt' });
      open();
      const renames: { level: number; name: string }[] = [];
      fixture.componentInstance.renameLevel.subscribe((r) => renames.push(r));
      const inputs = el.querySelectorAll<HTMLInputElement>('.names input');
      expect(inputs[0].value).toBe('Akt');
      inputs[0].value = ' Akt ';
      inputs[0].dispatchEvent(new Event('change'));
      inputs[1].value = 'Szene';
      inputs[1].dispatchEvent(new Event('change'));
      expect(renames).toEqual([{ level: 2, name: 'Szene' }]);
    });
  });
});
