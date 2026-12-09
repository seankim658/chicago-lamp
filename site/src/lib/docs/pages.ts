/**
 * The docs, in the order the sidebar lists them and the page links step through them.
 *
 * Each page's slug is its Markdown file's name without the extension, so a link
 * written as `guide.md` in one doc reaches the guide's page.
 */

import type { Component } from 'svelte';

export type DocGroup = 'Start here' | 'Reference';

export interface DocPage {
	readonly slug: string;
	readonly title: string;
	readonly description: string;
	readonly group: DocGroup;
	readonly load: () => Promise<{ default: Component }>;
}

export const DOC_GROUPS: readonly DocGroup[] = ['Start here', 'Reference'];

export const DOC_PAGES: readonly DocPage[] = [
	{
		slug: 'guide',
		title: 'How the data is made',
		description:
			"Where the data comes from, how each stop time is worked out, and what the files can't tell you.",
		group: 'Start here',
		load: () => import('#content/guide.md')
	},
	{
		slug: 'data-dictionary',
		title: 'Data dictionary',
		description: 'What each column of an event file holds, and how each time was found.',
		group: 'Reference',
		load: () => import('#content/data-dictionary.md')
	}
];

export function findDocPage(slug: string): DocPage | undefined {
	return DOC_PAGES.find((page) => page.slug === slug);
}

export function pagesInGroup(group: DocGroup): DocPage[] {
	return DOC_PAGES.filter((page) => page.group === group);
}

export interface DocNeighbours {
	readonly previous: DocPage | undefined;
	readonly next: DocPage | undefined;
}

export function neighboursOf(slug: string): DocNeighbours {
	const index = DOC_PAGES.findIndex((page) => page.slug === slug);
	if (index === -1) {
		return { previous: undefined, next: undefined };
	}
	return { previous: DOC_PAGES[index - 1], next: DOC_PAGES[index + 1] };
}
