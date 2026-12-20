/**
 * The guided discovery of the Radio Survey page - a Signal Probe, the choice of the alarm lines,
 * a line test per chosen line. The gateway runs it; this file turns its state into what the
 * progress bar and the dialogs show.
 */
import type { AlarmLine, GeniusDevice } from '$lib/types/models';
import { lineCodeText } from '$lib/genius/line';
import {
	LINE_TEST_STEP_MS,
	type Discovery,
	type DiscoveryLine,
	type DiscoveryResponder,
	type SurveyModel,
	type SurveyModule
} from '$lib/genius/radioSurvey';

/** What the page knows, handed to the dialogs of the discovery and read live by them. */
export type DiscoveryContext = {
	readonly discovery: Discovery;
	/** When the gateway sent that state (Date.now()) */
	readonly receivedAt: number;
	readonly alarmLines: AlarmLine[];
	readonly devices: GeniusDevice[];
	readonly model: SurveyModel | null;
	/** The radio is switched off: nothing can be sent */
	readonly radioOff: boolean;
};

/**
 * An alarm line after the Signal Probe: a registered one of the gateway, which can be chosen for a
 * line test, or one the Signal Probe found that is not registered (it has to be adopted first).
 */
export type ChoiceLine = {
	lineId: number;
	/** A registered alarm line of the gateway */
	registered: boolean;
	name: string;
	/** Line setting its radio modules told, e.g. "B.2"; empty if none answered */
	setting: string;
	/** Radio modules of the line that answered the Signal Probe */
	answered: number;
	/** Registered smoke detectors of the line, and how many of them answered */
	detectors: number;
	knownAnswered: number;
	/** The strongest signal of their answers in dBm; null if none answered */
	best: number | null;
};

const isLine = (id: number) => id !== 0 && id !== 0xffffffff;

/** The name of an alarm line: the one it has in the gateway, or its ID. */
export function alarmLineName(lineId: number, alarmLines: AlarmLine[]): string {
	const id = lineId >>> 0;
	return alarmLines.find((l) => l.id >>> 0 === id)?.name ?? `Alarm line ${id}`;
}

/**
 * The alarm lines after the Signal Probe: the registered ones of the gateway first, in their
 * order, then the ones the Signal Probe found that are not registered, most answers first.
 */
export function choiceLines(
	responders: DiscoveryResponder[],
	alarmLines: AlarmLine[],
	devices: GeniusDevice[]
): ChoiceLine[] {
	const lines = new Map<number, ChoiceLine>();
	for (const line of alarmLines) {
		if (!line.registered) continue; // listed below only if one of its radio modules answered
		const id = line.id >>> 0;
		lines.set(id, {
			lineId: id,
			registered: true,
			name: line.name,
			setting: '',
			answered: 0,
			detectors: devices.filter((d) => (d.radioModule?.lineId ?? 0) >>> 0 === id).length,
			knownAnswered: 0,
			best: null
		});
	}
	for (const r of responders) {
		const id = r.line >>> 0;
		if (!isLine(id)) continue;
		let line = lines.get(id);
		if (!line) {
			line = {
				lineId: id,
				registered: false,
				name: alarmLineName(id, alarmLines),
				setting: '',
				answered: 0,
				detectors: 0,
				knownAnswered: 0,
				best: null
			};
			lines.set(id, line);
		}
		line.answered++;
		if (r.known) line.knownAnswered++;
		if (!line.setting) line.setting = lineCodeText(r.code);
		line.best = line.best === null ? r.rssi : Math.max(line.best, r.rssi);
	}
	const all = [...lines.values()];
	return [
		...all.filter((l) => l.registered),
		...all.filter((l) => !l.registered).sort((p, q) => q.answered - p.answered || p.lineId - q.lineId)
	];
}

/** "about 4 minutes" for the line tests of `count` alarm lines */
export function lineTestsDuration(count: number): string {
	const minutes = Math.max(1, Math.round((count * LINE_TEST_STEP_MS) / 60000));
	return `about ${minutes} minute${minutes === 1 ? '' : 's'}`;
}

/** "9:05" */
export function clockText(ms: number): string {
	const s = Math.max(0, Math.ceil(ms / 1000));
	return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

/**
 * Time in the current step, counted on from the last state the gateway sent.
 * @param receivedAt When that state came (Date.now())
 */
export function stepElapsedMs(d: Discovery, receivedAt: number, nowMs: number = Date.now()): number {
	return (d.elapsedMs ?? 0) + Math.max(0, nowMs - receivedAt);
}

/** What the discovery came to, in one sentence. */
export function outcomeText(d: Discovery): string {
	switch (d.step) {
		case 'done':
			return d.reason ? `The discovery is over: ${lowerFirst(d.reason)}` : 'The discovery is done.';
		case 'cancelled':
			return 'The discovery was ended.';
		case 'failed':
			return `The discovery failed: ${lowerFirst(d.reason ?? 'reason not known.')}`;
		case 'alarm':
			return 'A detector alarmed: the discovery was stopped.';
		case 'interrupted':
			return 'The gateway restarted during a line test.';
		default:
			return '';
	}
}

/** How the line test of an alarm line went, in a few words. */
export function lineStepText(line: DiscoveryLine): string {
	switch (line.step) {
		case 'waiting':
			return 'Waiting';
		case 'running':
			return 'Running';
		case 'done':
			return 'Done';
		case 'stopped':
			return 'Ended early';
		case 'failed':
			return line.reason ? `Failed: ${lowerFirst(line.reason)}` : 'Failed';
		case 'alarm':
			return 'Stopped by an alarm';
		case 'skipped':
			return 'Not tested';
	}
}

/** What a line test found, from the survey as it is now. */
export type LineResult = {
	line: DiscoveryLine;
	name: string;
	/** Registered smoke detectors of the line heard in the test */
	heardKnown: SurveyModule[];
	/** Radio modules of the line heard in the test that belong to no registered smoke detector */
	found: SurveyModule[];
	/** Registered smoke detectors of the line not heard - only after a test that ran its full time */
	notHeard: SurveyModule[];
	/** Smoke detectors of the line marked as weak spots */
	weak: SurveyModule[];
};

export function lineResult(line: DiscoveryLine, model: SurveyModel, alarmLines: AlarmLine[]): LineResult {
	const id = line.line >>> 0;
	const heard = new Set((line.heard ?? []).map((sn) => sn >>> 0));
	const ofLine = model.modules.filter((m) => m.lineId === id);
	return {
		line,
		name: alarmLineName(id, alarmLines),
		heardKnown: ofLine.filter((m) => m.known && heard.has(m.sn)),
		found: ofLine.filter((m) => !m.known && heard.has(m.sn)),
		notHeard: line.step === 'done' ? ofLine.filter((m) => m.known && !heard.has(m.sn)) : [],
		weak: ofLine.filter((m) => model.weak[m.id] !== undefined)
	};
}

function lowerFirst(text: string): string {
	return text ? text[0].toLowerCase() + text.slice(1) : text;
}
