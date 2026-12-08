/**
 * An observer's recording session: what they agreed to, where they stand,
 * the last clock check and the trains recorded so far.
 *
 * Every change returns a new session, so the page can keep one in state and
 * save it after each change. Each recording is an observation as the CSV
 * writes it, with its time already corrected by the clock check.
 */

import type { ClockCheck } from './clock.ts';
import type { Observation } from '../observations/csv.ts';

export interface Session {
	/** The version of the consent wording the observer agreed to, or null before they agree. */
	readonly consentVersion: string | null;
	readonly stationId: string | null;
	/** The platform being recorded at, as a GTFS `stop_id`. */
	readonly stopId: string | null;
	readonly clock: ClockCheck | null;
	/** Oldest first. */
	readonly recordings: readonly Observation[];
	/** The recording Undo removes: the latest one, until the next tap or an undo. */
	readonly undoableId: string | null;
}

export interface Tap {
	readonly stopId: string;
	readonly routeId: string | null;
	/** The phone's own time of the tap, before correction. */
	readonly localMs: number;
}

/** Why a tap can't be recorded now, if it can't. */
export type RecordBlock = 'no-clock-check' | 'clock-moved-back';

export const NEW_SESSION: Session = {
	consentVersion: null,
	stationId: null,
	stopId: null,
	clock: null,
	recordings: [],
	undoableId: null
};

export function agree(session: Session, consentVersion: string): Session {
	return { ...session, consentVersion };
}

/** Choose a station, which leaves the platform to be chosen again. */
export function chooseStation(session: Session, stationId: string): Session {
	return { ...session, stationId, stopId: null };
}

export function choosePlatform(session: Session, stopId: string): Session {
	return { ...session, stopId };
}

export function keepClockCheck(session: Session, clock: ClockCheck): Session {
	return { ...session, clock };
}

/**
 * Return why a tap at `localMs` can't be recorded, or null when it can.
 *
 * A tap needs a clock check. A tap that would land before the check means the
 * phone's clock was set back since, so the check no longer fits it.
 */
export function recordBlock(session: Session, localMs: number): RecordBlock | null {
	if (session.clock === null) {
		return 'no-clock-check';
	}
	return localMs + session.clock.offsetMs < session.clock.checkedUtcMs ? 'clock-moved-back' : null;
}

/** Record a train, under `observationId`, which must be a new lower-case UUID. */
export function record(session: Session, tap: Tap, observationId: string): Session {
	const block = recordBlock(session, tap.localMs);
	if (block !== null || session.clock === null) {
		throw new Error(`a tap can't be recorded while the session has ${block ?? 'no-clock-check'}`);
	}
	const recording: Observation = {
		observationId,
		stopId: tap.stopId,
		routeId: tap.routeId,
		observedUtcMs: tap.localMs + session.clock.offsetMs,
		clockOffsetMs: session.clock.offsetMs,
		clockCheckedUtcMs: session.clock.checkedUtcMs
	};
	return { ...session, recordings: [...session.recordings, recording], undoableId: observationId };
}

export function undo(session: Session): Session {
	return session.undoableId === null ? session : remove(session, session.undoableId);
}

/** Set the line of one recording, or clear it with null. */
export function setLine(session: Session, observationId: string, routeId: string | null): Session {
	const recordings = session.recordings.map((recording) =>
		recording.observationId === observationId ? { ...recording, routeId } : recording
	);
	return { ...session, recordings };
}

export function remove(session: Session, observationId: string): Session {
	const recordings = session.recordings.filter(
		(recording) => recording.observationId !== observationId
	);
	const undoableId = session.undoableId === observationId ? null : session.undoableId;
	return { ...session, recordings, undoableId };
}

/** Clear every recording, keeping consent, the place and the clock check. */
export function clearRecordings(session: Session): Session {
	return { ...session, recordings: [], undoableId: null };
}
