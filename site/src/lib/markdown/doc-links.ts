/**
 * Turn a link from one doc to another into a link to that doc's page on the site.
 *
 * The docs link to each other by file name, such as `buses.md#5-time-each-stop`, so
 * the links also work when the Markdown is read on GitHub. Every doc's page is
 * served under /docs at its file name without the extension.
 */

const DOC_LINK = /^([a-z0-9-]+)\.md(#[^\s]*)?$/;

export function docLink(url: string): string | undefined {
	const match = DOC_LINK.exec(url);
	if (match === null) {
		return undefined;
	}
	const [, name, anchor] = match;
	return `/docs/${name}${anchor ?? ''}`;
}
