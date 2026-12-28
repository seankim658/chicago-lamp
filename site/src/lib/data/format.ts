/**
 * How the site writes sizes, counts, percentages, dates and times.
 *
 * Service dates are calendar dates with no time zone, so they are formatted
 * in UTC to keep the reader's zone from shifting them a day. Times, such as
 * when the manifest was written, are shown in Chicago time.
 */

const CHICAGO = 'America/Chicago';

const significant = new Intl.NumberFormat('en-US', { maximumSignificantDigits: 3 });
const whole = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 });
const compact = new Intl.NumberFormat('en-US', {
	notation: 'compact',
	maximumSignificantDigits: 3
});
const weekdayDayMonth = new Intl.DateTimeFormat('en-GB', {
	weekday: 'short',
	day: 'numeric',
	month: 'short',
	timeZone: 'UTC'
});
const dayMonth = new Intl.DateTimeFormat('en-GB', {
	day: 'numeric',
	month: 'short',
	timeZone: 'UTC'
});
const dayMonthYear = new Intl.DateTimeFormat('en-GB', {
	day: 'numeric',
	month: 'short',
	year: 'numeric',
	timeZone: 'UTC'
});
const dayLongMonthYear = new Intl.DateTimeFormat('en-GB', {
	day: 'numeric',
	month: 'long',
	year: 'numeric',
	timeZone: 'UTC'
});
const monthYear = new Intl.DateTimeFormat('en-GB', {
	month: 'long',
	year: 'numeric',
	timeZone: 'UTC'
});
const monthShort = new Intl.DateTimeFormat('en-US', { month: 'short', timeZone: 'UTC' });
const chicagoDayMonth = new Intl.DateTimeFormat('en-GB', {
	day: 'numeric',
	month: 'short',
	timeZone: CHICAGO
});
const chicagoHourMinute = new Intl.DateTimeFormat('en-GB', {
	hour: '2-digit',
	minute: '2-digit',
	hourCycle: 'h23',
	timeZone: CHICAGO
});

/** Write a size in decimal units, as file managers and R2 do. */
export function formatBytes(bytes: number): string {
	if (bytes < 1e6) return `${whole.format(bytes / 1e3)} kB`;
	if (bytes < 1e9) return `${significant.format(bytes / 1e6)} MB`;
	return `${significant.format(bytes / 1e9)} GB`;
}

export function formatRows(rows: number): string {
	return rows === 1 ? '1 row' : `${compact.format(rows)} rows`;
}

/** Write a count in full, such as "1,072,084". */
export function formatCount(count: number): string {
	return whole.format(count);
}

export function formatPercent(percent: number): string {
	return `${percent.toFixed(2)}%`;
}

/** Label a service date, given as YYYY-MM-DD, such as "Fri 18 Dec". */
export function dayLabel(date: string): string {
	return weekdayDayMonth.format(utcDate(date));
}

/** Write a service date, given as YYYY-MM-DD, in full, such as "18 December 2026". */
export function longDate(date: string): string {
	return dayLongMonthYear.format(utcDate(date));
}

/** Name a month, given as YYYY-MM, such as "December 2026". */
export function monthLabel(month: string): string {
	return monthYear.format(utcDate(`${month}-01`));
}

/** Name a month, given from 1 to 12, such as "Jan". */
export function shortMonth(month: number): string {
	return monthShort.format(Date.UTC(2000, month - 1, 1));
}

/** The days of a month a summary covers, such as "11 to 31". */
export function dayRange(firstDay: number, lastDay: number): string {
	return firstDay === lastDay ? String(firstDay) : `${firstDay} to ${lastDay}`;
}

/** The span from the oldest to the newest date, naming years only when they differ. */
export function dateSpan(oldest: string, newest: string): string {
	if (oldest === newest) return dayMonth.format(utcDate(newest));
	if (oldest.slice(0, 4) !== newest.slice(0, 4)) {
		return `${dayMonthYear.format(utcDate(oldest))} to ${dayMonthYear.format(utcDate(newest))}`;
	}
	const first =
		oldest.slice(0, 7) === newest.slice(0, 7)
			? String(Number(oldest.slice(8)))
			: dayMonth.format(utcDate(oldest));
	return `${first} to ${dayMonth.format(utcDate(newest))}`;
}

/** Write a UTC time, such as the manifest's, as its day and clock time in Chicago. */
export function chicagoTime(utc: string): string {
	const time = Date.parse(utc);
	return `${chicagoDayMonth.format(time)}, ${chicagoHourMinute.format(time)}`;
}

/** A DuckDB query of one bus events file, for readers to copy. */
export function duckdbQuery(fileUrl: string): string {
	return [
		'SELECT route_id,',
		'       count(*) AS stops,',
		'       median(arrival_delay_seconds) AS median_delay_s',
		`FROM '${fileUrl}'`,
		'WHERE arrival_delay_seconds IS NOT NULL',
		'GROUP BY route_id',
		'ORDER BY stops DESC',
		'LIMIT 10;'
	].join('\n');
}

function utcDate(date: string): number {
	return Date.parse(`${date}T00:00:00Z`);
}
