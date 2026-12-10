import { error } from '@sveltejs/kit';
import { DOC_PAGES, findDocPage } from '#lib/docs/pages.ts';
import type { EntryGenerator, PageLoad } from './$types';

export const entries: EntryGenerator = () => DOC_PAGES.map((page) => ({ slug: page.slug }));

export const load: PageLoad = async ({ params, data }) => {
	const doc = findDocPage(params.slug);
	if (doc === undefined) {
		error(404, `No doc is named ${params.slug}`);
	}
	const content = await doc.load();
	return { ...data, content: content.default };
};
