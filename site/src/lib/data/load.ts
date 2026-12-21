/**
 * Fetching the manifest from the public data domain.
 *
 * The page reads it in the browser on each visit, so it shows the files
 * published last night without the site being rebuilt.
 */

import { ManifestError, parseManifest, type Manifest } from './manifest.ts';

export const DATA_URL = 'https://data.chicago-lamp.com';
export const MANIFEST_URL = `${DATA_URL}/index.json`;

export type ManifestResult =
	| { readonly ok: true; readonly manifest: Manifest }
	| { readonly ok: false; readonly reason: string };

type Fetch = (url: string, init?: RequestInit) => Promise<Response>;

/**
 * Fetch and read the manifest, or give a reason a reader can be shown.
 *
 * A request cancelled through `signal` rejects, so a page that has moved on
 * shows nothing.
 */
export async function loadManifest(fetchFile: Fetch, signal: AbortSignal): Promise<ManifestResult> {
	let response: Response;
	try {
		response = await fetchFile(MANIFEST_URL, { signal });
	} catch (error) {
		if (signal.aborted) throw error;
		return { ok: false, reason: "The list of files couldn't be reached." };
	}
	if (!response.ok) {
		return { ok: false, reason: `The list of files answered with HTTP ${response.status}.` };
	}
	return readManifest(await response.text());
}

/** The address of a published file, given its path in the manifest. */
export function fileUrl(path: string): string {
	return `${DATA_URL}/${path}`;
}

function readManifest(body: string): ManifestResult {
	let value: unknown;
	try {
		value = JSON.parse(body);
	} catch {
		return { ok: false, reason: 'The list of files is not valid JSON.' };
	}
	try {
		return { ok: true, manifest: parseManifest(value) };
	} catch (error) {
		if (!(error instanceof ManifestError)) throw error;
		return {
			ok: false,
			reason: `The list of files is in a form this page can't read: ${error.message}`
		};
	}
}
