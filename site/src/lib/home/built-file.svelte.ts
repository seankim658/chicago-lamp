/**
 * A file the build makes from CTA's data, which it may have failed to make.
 *
 * It is fetched in the browser, since the site must build and open without it.
 */
export class BuiltFile<T> {
	/** The file's content, or null until it loads. */
	content = $state.raw<T | null>(null);
	/** True once the file is known to be missing or unreadable. */
	missing = $state(false);

	readonly #url: string;
	readonly #parse: (value: unknown) => T | null;

	/** `parse` returns null for a value that isn't what the page expects. */
	constructor(url: string, parse: (value: unknown) => T | null) {
		this.#url = url;
		this.#parse = parse;
	}

	/** Start loading the file, and return a function that stops it. */
	load(): () => void {
		const controller = new AbortController();
		void this.#fetch(controller.signal);
		return () => controller.abort();
	}

	async #fetch(signal: AbortSignal): Promise<void> {
		try {
			const response = await fetch(this.#url, { signal });
			this.content = response.ok ? this.#parse(await response.json()) : null;
			this.missing = this.content === null;
		} catch (error) {
			if (!signal.aborted) {
				this.missing = true;
				console.warn(`${this.#url} could not be loaded.`, error);
			}
		}
	}
}
