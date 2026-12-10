import { error } from '@sveltejs/kit';
import { heading_slug } from 'mdsvex';
import { columnGroupsIn } from '#lib/docs/dictionary.ts';
import { stepsIn } from '#lib/docs/steps.ts';
import type { PageServerLoad } from './$types';

// Every page is prerendered, so this runs only while the site is built.
const SOURCES = import.meta.glob<string>('/src/content/*.md', { query: '?raw', import: 'default' });

export const load: PageServerLoad = async ({ params }) => {
	const source = SOURCES[`/src/content/${params.slug}.md`];
	if (source === undefined) {
		error(404, `No doc is named ${params.slug}`);
	}
	const markdown = await source();
	return { steps: stepsIn(markdown, heading_slug), columnGroups: columnGroupsIn(markdown) };
};
