/**
 * The docs, in the order the sidebar lists them and the page links step through them.
 *
 * Each page's slug is its Markdown file's name without the extension, so a link
 * written as `buses.md` in one doc reaches the buses page.
 */

import type { Component } from 'svelte';

export type DocGroup = 'Collection' | 'Method' | 'Reference';

export interface DocPage {
	readonly slug: string;
	readonly title: string;
	/** A shorter name for the docs menu, where the group already says what the page is. */
	readonly navTitle?: string;
	readonly description: string;
	readonly group: DocGroup;
	readonly load: () => Promise<{ default: Component }>;
}

export const DOC_GROUPS: readonly DocGroup[] = ['Collection', 'Method', 'Reference'];

export const DOC_PAGES: readonly DocPage[] = [
	{
		slug: 'data-sources',
		title: 'Data sources',
		description: 'The feeds, how often each is polled, and how long responses are kept.',
		group: 'Collection',
		load: () => import('#content/data-sources.md')
	},
	{
		slug: 'missing-data',
		title: 'Missing data',
		description: 'How positions are lost, and how each loss is detected.',
		group: 'Collection',
		load: () => import('#content/missing-data.md')
	},
	{
		slug: 'buses',
		title: 'Bus stop times',
		navTitle: 'Buses',
		description: 'How bus positions become stop times, in eight steps.',
		group: 'Method',
		load: () => import('#content/buses.md')
	},
	{
		slug: 'trains',
		title: 'Train arrivals',
		navTitle: 'Trains',
		description: 'How train positions become arrival times, in six steps.',
		group: 'Method',
		load: () => import('#content/trains.md')
	},
	{
		slug: 'data-dictionary',
		title: 'Data dictionary',
		description: 'The columns in the event files and the methods used for times.',
		group: 'Reference',
		load: () => import('#content/data-dictionary.md')
	},
	{
		slug: 'never-guessed',
		title: 'Null values',
		description: 'When a value is null, and why.',
		group: 'Reference',
		load: () => import('#content/never-guessed.md')
	},
	{
		slug: 'known-limits',
		title: 'Known limits',
		description: "What the data can't show, and where it can be wrong.",
		group: 'Reference',
		load: () => import('#content/known-limits.md')
	},
	{
		slug: 'rules',
		title: 'Rules and constants',
		description: 'Each processing rule, with a link to the code that sets it.',
		group: 'Reference',
		load: () => import('#content/rules.md')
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
