import {
  charStyleIdOf,
  effectiveClipStyle,
  effectiveTextStyle,
  Feature,
  ParagraphStyle,
  pickAttributes,
  StructureTag,
} from './models';

function tag(over: Partial<StructureTag> = {}): StructureTag {
  return { id: 't', at: 0, ordinal: 0, level: 1, title: '', origin: 'user', style_id: null, char_style_id: null, style: {}, ...over };
}

const styles: ParagraphStyle[] = [
  { id: 'char-a', target: 'character', name: 'Betont', attributes: { italic: true, color: '#111111', size: 10 } },
  { id: 'char-b', target: 'character', name: 'Rot', attributes: { color: '#c2410c', clipView: 'motion' } },
  { id: 'para-h1', target: 'paragraph', name: 'H1', attributes: { size: 20, bold: true, outlineLevel: 1, charStyleId: 'char-a' } },
];

describe('pickAttributes', () => {
  it('keeps only the given keys with a value', () => {
    expect(pickAttributes({ bold: true, italic: null, size: undefined, align: 'left' } as object, ['bold', 'italic', 'size'])).toEqual({ bold: true });
  });
});

describe('charStyleIdOf', () => {
  it('prefers the paragraph’s own character style, then the paragraph style’s', () => {
    expect(charStyleIdOf(tag({ style_id: 'para-h1', char_style_id: 'char-b' }), styles)).toBe('char-b');
    expect(charStyleIdOf(tag({ style_id: 'para-h1' }), styles)).toBe('char-a');
    expect(charStyleIdOf(tag(), styles)).toBeNull();
    expect(charStyleIdOf(tag({ style_id: 'deleted' }), styles)).toBeNull();
  });
});

describe('effectiveTextStyle', () => {
  it('layers character style < paragraph style < the paragraph’s own formatting', () => {
    const look = effectiveTextStyle(tag({ style_id: 'para-h1', style: { color: '#0f766e', outlineLevel: 0 } }), styles);
    expect(look).toEqual({ italic: true, size: 20, bold: true, outlineLevel: 0, color: '#0f766e' });
  });

  it('never leaks the paragraph style’s link to its character style', () => {
    expect(effectiveTextStyle(tag({ style_id: 'para-h1' }), styles)).not.toHaveProperty('charStyleId');
  });

  it('takes only character attributes from a character style', () => {
    const odd: ParagraphStyle[] = [{ id: 'c', target: 'character', name: 'x', attributes: { bold: true, align: 'center' } }];
    expect(effectiveTextStyle(tag({ char_style_id: 'c' }), odd)).toEqual({ bold: true });
  });

  it('falls back to the own formatting when the styles are gone', () => {
    expect(effectiveTextStyle(tag({ style_id: 'gone', char_style_id: 'gone', style: { bold: true } }), styles)).toEqual({ bold: true });
  });
});

describe('effectiveClipStyle', () => {
  const feature = (over: Partial<Feature>): Feature => ({
    id: 'f', type: 'clip_style', start: 0, end: 10, properties: {}, style_id: null, origin: 'user', ...over,
  });

  it('is empty without a feature', () => {
    expect(effectiveClipStyle(undefined, styles)).toEqual({});
  });

  it('puts the feature’s own properties over its character style', () => {
    expect(effectiveClipStyle(feature({ style_id: 'char-b', properties: { clipView: 'om', clipSize: 40 } }), styles)).toEqual({
      color: '#c2410c',
      clipView: 'om',
      clipSize: 40,
    });
  });
});
