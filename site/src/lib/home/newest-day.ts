import type { PublishedFile, ServiceDate } from '#lib/data/manifest.ts';

/** The event files of a service date that has both. */
export interface PublishedDay {
	readonly date: string;
	readonly busEvents: PublishedFile;
	readonly railEvents: PublishedFile;
}

/** Return the newest of `dates`, newest first, with both event files, or null when none has. */
export function newestDay(dates: readonly ServiceDate[]): PublishedDay | null {
	for (const { date, busEvents, railEvents } of dates) {
		if (busEvents !== null && railEvents !== null) {
			return { date, busEvents, railEvents };
		}
	}
	return null;
}
