import adapter from '@sveltejs/adapter-static';
import { sveltekit } from '@sveltejs/kit/vite';
import tailwindcss from '@tailwindcss/vite';
import { mdsvex } from 'mdsvex';
import { defineConfig } from 'vitest/config';
import { docLink } from './src/lib/markdown/doc-links.ts';

export default defineConfig({
	plugins: [
		tailwindcss(),
		mdsvex({ extensions: ['.md'], heading_ids: true, rewrite: docLink }),
		sveltekit({ adapter: adapter() })
	],
	test: {
		include: ['src/**/*.test.ts']
	}
});
