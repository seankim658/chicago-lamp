import { describe, expect, it } from 'vitest';
import { DOC_GROUPS, DOC_PAGES, findDocPage, neighboursOf, pagesInGroup } from './pages.ts';

describe('the docs registry', () => {
	it('gives every page a different slug', () => {
		const slugs = DOC_PAGES.map((page) => page.slug);

		expect(new Set(slugs).size).toBe(slugs.length);
	});

	it('lists every page under one of the groups', () => {
		const listed = DOC_GROUPS.flatMap((group) => pagesInGroup(group));

		expect(listed).toHaveLength(DOC_PAGES.length);
	});

	it('finds a page by its slug, and nothing for an unknown one', () => {
		expect(findDocPage('guide')?.title).toBe('How the data is made');
		expect(findDocPage('nowhere')).toBeUndefined();
	});

	it('steps from each page to the ones either side', () => {
		const first = DOC_PAGES[0];
		const second = DOC_PAGES[1];

		expect(neighboursOf(first.slug)).toEqual({ previous: undefined, next: second });
		expect(neighboursOf(second.slug).previous).toBe(first);
	});

	it('gives an unknown page no neighbours', () => {
		expect(neighboursOf('nowhere')).toEqual({ previous: undefined, next: undefined });
	});
});
