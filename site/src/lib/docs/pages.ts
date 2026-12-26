/**
 * The docs, in the order the sidebar lists them and the page links step through them.
 *
 * Each page's slug is its Markdown file's name without the extension, so a link
 * written as `buses.md` in one doc reaches the buses page.
 */

import type { Component } from 'svelte';

export type DocGroup = 'Start here' | 'How times are found' | 'Reference';

export interface DocPage {
	readonly slug: string;
	readonly title: string;
	/** A shorter name for the docs menu, where the group already says what the page is. */
	readonly navTitle?: string;
	readonly description: string;
	readonly group: DocGroup;
	readonly load: () => Promise<{ default: Component }>;
}

export const DOC_GROUPS: readonly DocGroup[] = ['Start here', 'How times are found', 'Reference'];

export const DOC_PAGES: readonly DocPage[] = [
	{
		slug: 'data-sources',
		title: 'Where the data comes from',
		description: 'The feeds, how often each is asked, and how long the answers are kept.',
		group: 'Start here',
		load: () => import('#content/data-sources.md')
	},
	{
		slug: 'missing-data',
		title: 'What can go missing',
		description: 'Every way a position can be lost, and how each loss is noticed.',
		group: 'Start here',
		load: () => import('#content/missing-data.md')
	},
	{
		slug: 'buses',
		title: 'Buses, step by step',
		navTitle: 'Buses',
		description: 'Eight steps from a day of pings to a file of bus stop times.',
		group: 'How times are found',
		load: () => import('#content/buses.md')
	},
	{
		slug: 'trains',
		title: 'Trains, step by step',
		navTitle: 'Trains',
		description: 'Six steps from a day of train reports to a file of arrivals.',
		group: 'How times are found',
		load: () => import('#content/trains.md')
	},
	{
		slug: 'data-dictionary',
		title: 'Data dictionary',
		description: 'What each column of an event file holds, and how each time was found.',
		group: 'Reference',
		load: () => import('#content/data-dictionary.md')
	},
	{
		slug: 'never-guessed',
		title: 'What we never guess',
		description: 'Where the data leaves a value null rather than guess it.',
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
		title: 'Every rule and number',
		description: 'Each rule in plain words, beside the line of code that sets it.',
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
