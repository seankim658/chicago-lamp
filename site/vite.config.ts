import adapter from '@sveltejs/adapter-static';
import { sveltekit } from '@sveltejs/kit/vite';
import tailwindcss from '@tailwindcss/vite';
import { mdsvex } from 'mdsvex';
import { fileURLToPath } from 'node:url';
import { searchForWorkspaceRoot } from 'vite';
import { defineConfig } from 'vitest/config';
import { docLink } from './src/lib/markdown/doc-links.ts';

export default defineConfig({
	plugins: [
		tailwindcss(),
		mdsvex({
			extensions: ['.md'],
			heading_ids: true,
			rewrite: docLink,
			components: '#lib/docs/markdown-components.ts'
		}),
		sveltekit({ adapter: adapter() })
	],
	server: {
		fs: {
			// The observation format lives beside the Python schemas, outside the site.
			allow: [
				searchForWorkspaceRoot(process.cwd()),
				fileURLToPath(
					new URL(
						'../packages/shared/lamp-schemas/src/lamp_schemas/observations.json',
						import.meta.url
					)
				)
			]
		}
	},
	test: {
		include: ['src/**/*.test.ts']
	}
});
