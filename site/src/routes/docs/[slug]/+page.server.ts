import { error } from '@sveltejs/kit';
import { heading_slug } from 'mdsvex';
import { stepsIn } from '#lib/docs/steps.ts';
import type { PageServerLoad } from './$types';

// Every page is prerendered, so this runs only while the site is built.
const SOURCES = import.meta.glob<string>('/src/content/*.md', { query: '?raw', import: 'default' });

export const load: PageServerLoad = async ({ params }) => {
	const source = SOURCES[`/src/content/${params.slug}.md`];
	if (source === undefined) {
		error(404, `No doc is named ${params.slug}`);
	}
	return { steps: stepsIn(await source(), heading_slug) };
};
