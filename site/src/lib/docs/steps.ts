/**
 * The numbered steps of a doc, read from its Markdown, so the row of steps
 * under a page's title and the numbers in its headings come from the
 * headings themselves. A step is a level-two heading that starts with its
 * number, such as `## 5. Time each stop`.
 */

export interface Step {
	readonly number: number;
	readonly title: string;
	/** The heading's id, the same one the page gives the heading. */
	readonly id: string;
}

const STEP_HEADING = /^## (\d+)\. (.+)$/;
/** Characters that would make Markdown of a title, which a step's title is shown without. */
const MARKDOWN = /[`*_[\]<>]/;

export function stepsIn(markdown: string, slug: (text: string) => string): Step[] {
	const steps: Step[] = [];
	for (const line of markdown.split('\n')) {
		const match = STEP_HEADING.exec(line.trimEnd());
		if (match === null) {
			continue;
		}
		const [, digits, title] = match;
		const number = Number(digits);
		checkStep(number, title, steps.length + 1);
		steps.push({ number, title, id: slug(`${digits}. ${title}`) });
	}
	return steps;
}

function checkStep(number: number, title: string, expected: number): void {
	if (number !== expected) {
		throw new Error(
			`steps must be numbered from 1 without gaps, but step ${expected} is numbered ${number}`
		);
	}
	if (MARKDOWN.test(title)) {
		throw new Error(`a step's title must be plain text, but step ${number} is "${title}"`);
	}
}

export function stepWithId(steps: readonly Step[], id: string | undefined): Step | undefined {
	return id === undefined ? undefined : steps.find((step) => step.id === id);
}
