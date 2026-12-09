import { describe, expect, it } from 'vitest';
import { docLink } from './doc-links';

describe('docLink', () => {
	it('sends a link to another doc to its page', () => {
		expect(docLink('buses.md')).toBe('/docs/buses');
	});

	it('keeps the anchor of a link to a heading in another doc', () => {
		expect(docLink('data-dictionary.md#time-methods')).toBe('/docs/data-dictionary#time-methods');
	});

	it.each([
		'#known-limits',
		'https://github.com/seankim658/chicago-lamp/blob/main/README.md',
		'../README.md',
		'notes.txt'
	])('leaves %s as written', (url) => {
		expect(docLink(url)).toBeUndefined();
	});
});
