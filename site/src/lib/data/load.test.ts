import { describe, expect, it } from 'vitest';
import { fileUrl, loadManifest, MANIFEST_URL } from './load.ts';

const MANIFEST = {
	manifest_version: 1,
	generated_at: '2026-12-20T09:54:40Z',
	notice: 'This data is provided by the Chicago Transit Authority.',
	dictionary: 'https://chicago-lamp.com/docs/data-dictionary',
	files: []
};

type Fetch = (url: string, init?: RequestInit) => Promise<Response>;

function answering(body: string, status = 200): Fetch {
	return () => Promise.resolve(new Response(body, { status }));
}

function load(fetchFile: Fetch) {
	return loadManifest(fetchFile, new AbortController().signal);
}

describe('loadManifest', () => {
	it('fetches the manifest from the data domain, with the signal given', async () => {
		const requests: { url: string; signal: AbortSignal | null | undefined }[] = [];
		const controller = new AbortController();
		const fetchFile: Fetch = (url, init) => {
			requests.push({ url, signal: init?.signal });
			return Promise.resolve(new Response(JSON.stringify(MANIFEST)));
		};

		const result = await loadManifest(fetchFile, controller.signal);

		expect(result).toMatchObject({ ok: true, manifest: { notice: MANIFEST.notice } });
		expect(requests).toEqual([{ url: MANIFEST_URL, signal: controller.signal }]);
		expect(MANIFEST_URL).toBe('https://data.chicago-lamp.com/index.json');
	});

	it('says the list could not be reached when the request fails', async () => {
		const result = await load(() => Promise.reject(new TypeError('Failed to fetch')));

		expect(result).toEqual({ ok: false, reason: "The list of files couldn't be reached." });
	});

	it('names the status of a refused request', async () => {
		expect(await load(answering('busy', 503))).toEqual({
			ok: false,
			reason: 'The list of files answered with HTTP 503.'
		});
	});

	it('says so when the answer is not JSON', async () => {
		expect(await load(answering('<html>'))).toEqual({
			ok: false,
			reason: 'The list of files is not valid JSON.'
		});
	});

	it("passes on the reader's reason for a manifest it can't read", async () => {
		const result = await load(answering(JSON.stringify({ ...MANIFEST, manifest_version: 2 })));

		expect(result).toEqual({
			ok: false,
			reason:
				"The list of files is in a form this page can't read: manifest_version must be 1, got 2"
		});
	});

	it('lets a cancelled request end as cancelled', async () => {
		const controller = new AbortController();
		controller.abort();
		const fetchFile: Fetch = (_url, init) =>
			Promise.reject(init?.signal?.reason ?? new Error('no signal'));

		await expect(loadManifest(fetchFile, controller.signal)).rejects.toBe(controller.signal.reason);
	});
});

describe('fileUrl', () => {
	it("gives a published file's address on the data domain", () => {
		expect(fileUrl('bus/events/2026-12-18.parquet')).toBe(
			'https://data.chicago-lamp.com/bus/events/2026-12-18.parquet'
		);
	});
});
