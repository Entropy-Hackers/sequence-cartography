import { Kind } from './kinds';

/** A few kinds for tests. */
export const TEST_KINDS: Kind[] = [
  ['movie', 'Movie', 'Film', 'Filme'],
  ['music', 'Music', 'Musikstück', 'Musikstücke'],
  ['genetics', 'Genetics', 'Genom', 'Genome'],
].map(([id, name, one, many]) => ({ id, name, one, many, icon: 'x', unit: { base: 'ms', show: 'time', name: '' }, playback: 'none', per_turn: 1, clip_size: 42, min_clip: 200, attributes: [] }));
