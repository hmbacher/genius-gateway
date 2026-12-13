/**
 * Radio survey: which smoke detector (radio module) hears which, and how well the gateway hears
 * them. The gateway collects it from the probes the radio modules exchange after the start of a
 * line test, from the packets they pass on, from their radio link supervision and from its own
 * Signal Probe. This file turns that into what the map and the matrix show; it draws nothing.
 */
import type { AlarmLine, GeniusDevice } from '$lib/types/models';
import { getCurrentRadioModuleFaults, getCurrentSmokeDetectorFaults } from '$lib/utils/deviceStatus';
import { lineCodeText, resolveLineSetting } from '$lib/genius/line';
import { formatAgo } from '$lib/utils/formatDate';

/** Node of the gateway on the map. */
export const GATEWAY_NODE = 'gw';
/** Serial the gateway stores its own place under. */
export const GATEWAY_SN = 0xfffffffe;
/** What a link is known from (bits of the third value of a `hears` entry). */
export const BY_PROBE = 1; // the hearer answered the other module's question after the start of a test
export const BY_FORWARD = 2; // the hearer passed a packet on that it received from the other module itself
export const BY_PRESENT = 4; // the hearer confirmed in the radio link supervision that it hears the module
/** A smoke detector that asked this often in a line test went without an answer for too long. */
export const ASKED_WEAK = 3;

/** The survey as the gateway returns it (GET /rest/radio-survey). Times are epoch seconds, 0 = the
 *  gateway's clock was not set. */
export type RadioSurveyData = {
	version: number;
	locked: boolean;
	modules: {
		sn: number;
		line?: number;
		code?: number;
		rssi?: number;
		rssiTime?: number;
		/** The other direction: how well it heard a Signal Probe of the gateway, as its answer told */
		gwRssi?: number;
		gwRssiTime?: number;
		seen: number;
		/** How often it asked who hears it in the last guided line test of its alarm line */
		asked?: number;
		/** Whom this module hears: [serial, when, what it is known from (BY_* bits)] */
		hears: [number, number, number?][];
		/** Whom it reported as missing (radio link supervision): [serial, when] */
		misses?: [number, number][];
	}[];
	positions: { sn: number; x: number; y: number }[];
	runs: { line: number; time: number; modules: number; links: number }[];
	full: boolean;
	limits: { modules: number; links: number };
	discovery: Discovery;
	/** A line test the gateway started and could not end (it restarted during the test) */
	openTest?: { line: number; code: number; time: number };
};

export type DiscoveryStep =
	| 'idle'
	| 'probe'
	| 'choose'
	| 'lines'
	| 'alarm-wait'
	| 'done'
	| 'cancelled'
	| 'failed'
	| 'alarm'
	| 'interrupted';

export type DiscoveryLineStep =
	| 'waiting'
	| 'running'
	| 'done'
	| 'stopped'
	| 'failed'
	| 'alarm'
	| 'skipped';

/** A radio module that answered the Signal Probe of a discovery. */
export type DiscoveryResponder = {
	sn: number;
	line: number;
	code: number;
	rssi: number;
	/** How well it heard the probe, as its answer told; missing if it did not tell */
	gwRssi?: number;
	/** It belongs to a registered smoke detector */
	known: boolean;
};

export type DiscoveryLine = {
	line: number;
	/** The line setting the test is sent with */
	code: number;
	/** An alarm line of the gateway */
	registered: boolean;
	step: DiscoveryLineStep;
	reason?: string;
	started: boolean;
	endSent: boolean;
	/** A test that was sent and not ended: how long the smoke detectors may still be in it; -1: not known */
	testLeftMs?: number;
	startedAt?: number;
	/** Radio modules of the line heard during the test */
	modules: number;
	/** Radio modules of other installations that answered the line's modules */
	others: number;
	links: number;
	/** The radio modules heard during the test, the others included, once it is over */
	heard?: number[];
};

/** The guided discovery: Signal Probe, choice of the alarm lines, their line tests. */
export type Discovery = {
	id: number;
	step: DiscoveryStep;
	reason?: string;
	withProbe?: boolean;
	startedAt?: number;
	/** Only while it runs: time in the current step and how long the step takes */
	elapsedMs?: number;
	stepMs?: number;
	/** Index in `lines` of the line under test, -1 before the first */
	current?: number;
	responders?: DiscoveryResponder[];
	lines?: DiscoveryLine[];
};

/** Event `radio-survey`. */
export type RadioSurveyEvent = {
	phase: 'discovery' | 'changed';
	discovery?: Discovery;
};

/** The discovery runs: nothing else is sent, and the survey is not cleared. */
export function discoveryRunning(d: Discovery | null | undefined): boolean {
	return !!d && ['probe', 'choose', 'lines', 'alarm-wait'].includes(d.step);
}

/** The discovery is over and its result was not put away yet. */
export function discoveryOver(d: Discovery | null | undefined): boolean {
	return !!d && ['done', 'cancelled', 'failed', 'alarm', 'interrupted'].includes(d.step);
}

/** A line test that was sent and not ended, while the smoke detectors may still be in it. */
export function openLineTest(d: Discovery | null | undefined): DiscoveryLine | undefined {
	if (!d || discoveryRunning(d)) return undefined;
	return d.lines?.find((l) => l.started && !l.endSent && l.testLeftMs !== 0);
}

/** Time a line test of a discovery listens; the end on air and a pause follow. */
export const LINE_TEST_MS = 90000;
/** Time of one line test in a discovery, from its start to the start of the next one. */
export const LINE_TEST_STEP_MS = 100000;

export type SurveyModule = {
	/** Serial of the radio module as text - the id of its node. */
	id: string;
	sn: number;
	name: string;
	/** Its alarm line (0: not known). */
	lineId: number;
	/** Registered as a smoke detector in the gateway. */
	known: boolean;
	/** How well the gateway hears it, in dBm; null: not at all. */
	rssi: number | null;
	rssiTime: number;
	/** How well it heard a Signal Probe of the gateway, in dBm, as it told; null: not known. */
	gwRssi: number | null;
	gwRssiTime: number;
	/** How often it asked who hears it in the last guided line test of its alarm line (0: not heard asking) */
	asked: number;
	alarm: boolean;
	faults: string[];
};

export type SurveyLink = {
	a: string;
	b: string;
	/** a hears b */
	ab: boolean;
	/** b hears a */
	ba: boolean;
	both: boolean;
	/** What "a hears b" / "b hears a" is known from (BY_* bits, 0: not known) */
	abHow: number;
	baHow: number;
	/** When a reported b / b reported a as missing (0: time not known); null: no such report */
	abMissing: number | null;
	baMissing: number | null;
	/** One of the two reported the other as missing */
	missing: boolean;
	/** When it was last confirmed (the older direction of a two-way link); 0: time not known. */
	seen: number;
};

export type SurveyLine = {
	id: number;
	name: string;
	/** Line setting, e.g. "A.3"; empty when not known. */
	setting: string;
	/** An alarm line of the gateway (as opposed to one only named by an unknown module). */
	registered: boolean;
	/** The radio modules of the line have been seen probing each other. */
	surveyed: boolean;
	lastRun?: { time: number; modules: number; links: number };
};

export type SurveyModel = {
	modules: SurveyModule[];
	links: SurveyLink[];
	lines: SurveyLine[];
	byId: Record<string, SurveyModule>;
	/** Places set by hand, by node id. */
	places: Record<string, { x: number; y: number }>;
	/** Weak spots: node id -> why. */
	weak: Record<string, string>;
	/** Registered smoke detectors that cannot be shown: the serial of their radio module is not known. */
	withoutModule: number;
};

export type SurveyFilter = {
	/** 'all' or the id of one alarm line */
	line: 'all' | number;
	/** Show smoke detectors that are not registered */
	unknown: boolean;
	/** Draw the links between smoke detectors */
	links: boolean;
	/** Mark the weak spots */
	mark: boolean;
};

export type SurveyView = {
	model: SurveyModel;
	modules: SurveyModule[];
	/** Links between the modules on screen that are drawn */
	links: SurveyLink[];
	/** All links between the modules on screen */
	all: SurveyLink[];
	byId: Record<string, SurveyModule>;
	/** Marked modules on screen: node id -> why */
	flagged: Record<string, string>;
};

/** Signal classes of the link to the gateway - the thresholds of the Signal Probe's "Good" and "Fair". */
export function rssiClass(rssi: number): { name: string; color: string; width: number } {
	if (rssi >= -70) return { name: 'good', color: '#0aac23', width: 4 };
	if (rssi >= -80) return { name: 'fair', color: '#e0a100', width: 3 };
	return { name: 'weak', color: '#dc3c3d', width: 2 };
}

/**
 * The link between the gateway and a smoke detector goes both ways: the gateway has to hear its
 * alarm, the smoke detector what the gateway sends. The weaker direction counts.
 * @returns dBm; null if the gateway does not hear the smoke detector
 */
export function gatewayLink(m: SurveyModule): number | null {
	if (m.rssi === null) return null;
	return m.gwRssi !== null ? Math.min(m.rssi, m.gwRssi) : m.rssi;
}

/** Both directions of the link to the gateway, for a tooltip or the details. */
export function gatewayLinkText(m: SurveyModule): string {
	if (m.rssi === null) return 'not heard by the gateway';
	return (
		`gateway hears it at ${m.rssi} dBm` +
		(m.gwRssi !== null ? `, it hears the gateway at ${m.gwRssi} dBm` : '')
	);
}

/** "3 min ago" for a time of the survey; the gateway had no clock for a time of 0. */
export function seenText(time: number, nowMs: number = Date.now()): string {
	return time > 0 ? formatAgo(new Date(time * 1000), nowMs) : 'time not known';
}

/** Radio modules pass a frame on for their own alarm line only. */
export function sameLine(p: SurveyModule, q: SurveyModule): boolean {
	return p.lineId !== 0 && p.lineId === q.lineId;
}

export function lineOf(model: SurveyModel, m: SurveyModule): SurveyLine | undefined {
	return model.lines.find((l) => l.id === m.lineId);
}

export function lineText(model: SurveyModel, m: SurveyModule): string {
	const line = lineOf(model, m);
	if (!line) return 'alarm line not known';
	return line.setting ? `${line.name} (${line.setting})` : line.name;
}

export function stateText(m: SurveyModule): string {
	return m.alarm ? 'Alarm' : m.faults.length ? 'Fault: ' + m.faults.join(', ') : '';
}

/** How well a module of the survey heard the gateway */
function towardsGateway(heard: RadioSurveyData['modules'][number] | undefined): {
	gwRssi: number | null;
	gwRssiTime: number;
} {
	const gwRssi = heard?.gwRssi !== undefined && heard.gwRssi < 0 ? heard.gwRssi : null;
	return { gwRssi, gwRssiTime: gwRssi !== null ? (heard?.gwRssiTime ?? 0) : 0 };
}

/**
 * The survey joined with the smoke detectors and alarm lines of the gateway.
 *
 * Every registered smoke detector is part of it, heard or not; radio modules the gateway does
 * not know are added as unknown smoke detectors.
 */
export function buildModel(
	data: RadioSurveyData,
	devices: GeniusDevice[],
	alarmLines: AlarmLine[]
): SurveyModel {
	const surveyed = new Map(data.modules.map((m) => [m.sn >>> 0, m]));
	const modules: SurveyModule[] = [];
	const byId: Record<string, SurveyModule> = {};
	let withoutModule = 0;

	for (const device of devices) {
		const sn = (device.radioModule?.sn ?? 0) >>> 0;
		if (sn === 0 || byId[String(sn)]) {
			if (sn === 0) withoutModule++;
			continue;
		}
		const heard = surveyed.get(sn);
		// The newest measurement counts: the survey's, or the Signal Probe's kept with the detector -
		// which also knows "asked, no answer" (0).
		let rssi: number | null = heard?.rssi !== undefined && heard.rssi < 0 ? heard.rssi : null;
		let rssiTime = rssi !== null ? (heard?.rssiTime ?? 0) : 0;
		const probed = device.radioModule.lastRangeTest;
		if (probed) {
			const probedS = Math.floor(new Date(probed).getTime() / 1000);
			if (rssi === null || probedS > rssiTime) {
				const value = device.radioModule.rssi ?? 0;
				rssi = value < 0 ? value : null;
				rssiTime = probedS;
			}
		}
		const module: SurveyModule = {
			id: String(sn),
			sn,
			name: device.location || `Smoke detector ${device.smokeDetector?.sn ?? sn}`,
			lineId: (device.radioModule.lineId ?? heard?.line ?? 0) >>> 0,
			known: true,
			rssi,
			rssiTime,
			...towardsGateway(heard),
			asked: heard?.asked ?? 0,
			alarm: device.isAlarming,
			faults: [...getCurrentSmokeDetectorFaults(device), ...getCurrentRadioModuleFaults(device)]
		};
		modules.push(module);
		byId[module.id] = module;
	}

	for (const heard of data.modules) {
		const sn = heard.sn >>> 0;
		if (byId[String(sn)]) continue;
		const module: SurveyModule = {
			id: String(sn),
			sn,
			name: `Radio module ${sn}`,
			lineId: (heard.line ?? 0) >>> 0,
			known: false,
			rssi: heard.rssi !== undefined && heard.rssi < 0 ? heard.rssi : null,
			rssiTime: heard.rssiTime ?? 0,
			...towardsGateway(heard),
			asked: heard.asked ?? 0,
			alarm: false,
			faults: []
		};
		modules.push(module);
		byId[module.id] = module;
	}

	// One link per pair, with both directions
	const pairs = new Map<string, SurveyLink & { times: number[] }>();
	/** The pair of a module and another one, and whether the module is its `a` */
	const pairOf = (sn: number, otherSn: number): [SurveyLink & { times: number[] }, boolean] | null => {
		const mine = String(sn >>> 0);
		const other = String(otherSn >>> 0);
		if (!byId[mine] || !byId[other] || mine === other) return null;
		const first = sn >>> 0 < otherSn >>> 0;
		const a = first ? mine : other;
		const b = first ? other : mine;
		let link = pairs.get(a + '-' + b);
		if (!link) {
			link = {
				a,
				b,
				ab: false,
				ba: false,
				both: false,
				abHow: 0,
				baHow: 0,
				abMissing: null,
				baMissing: null,
				missing: false,
				seen: 0,
				times: []
			};
			pairs.set(a + '-' + b, link);
		}
		return [link, first];
	};
	for (const heard of data.modules) {
		for (const [otherSn, time, how] of heard.hears ?? []) {
			const found = pairOf(heard.sn, otherSn);
			if (!found) continue;
			const [link, first] = found;
			if (first) {
				link.ab = true;
				link.abHow = how ?? BY_PROBE;
			} else {
				link.ba = true;
				link.baHow = how ?? BY_PROBE;
			}
			link.times.push(time);
		}
	}
	// A module is heard or missed, not both: a report of the radio link supervision ends the link
	for (const heard of data.modules) {
		for (const [otherSn, time] of heard.misses ?? []) {
			const found = pairOf(heard.sn, otherSn);
			if (!found) continue;
			const [link, first] = found;
			if (first && !link.ab) link.abMissing = time;
			else if (!first && !link.ba) link.baMissing = time;
		}
	}
	const links: SurveyLink[] = [...pairs.values()].map(({ times, ...link }) => {
		const known = times.filter((t) => t > 0);
		const seen = known.length === times.length && known.length ? Math.min(...known) : 0;
		return {
			...link,
			both: link.ab && link.ba,
			missing: link.abMissing !== null || link.baMissing !== null,
			seen
		};
	});

	// Alarm lines: those of the gateway, and those only an unknown module names
	const lines: SurveyLine[] = alarmLines.map((line) => ({
		id: line.id >>> 0,
		name: line.name,
		setting: lineCodeText(resolveLineSetting(line, devices).code),
		registered: true,
		surveyed: false
	}));
	for (const module of modules) {
		if (module.lineId === 0 || lines.some((l) => l.id === module.lineId)) continue;
		const code = surveyed.get(module.sn)?.code;
		lines.push({
			id: module.lineId,
			name: `Line ${module.lineId}`,
			setting: code !== undefined ? lineCodeText(code) : '',
			registered: false,
			surveyed: false
		});
	}
	for (const line of lines) {
		const run = data.runs.find((r) => r.line >>> 0 === line.id);
		if (run) line.lastRun = { time: run.time, modules: run.modules, links: run.links };
		// A line counts as surveyed once its modules asked each other. A passed-on packet or a report
		// of the supervision tells about one pair only - too little to judge a whole line by.
		line.surveyed =
			!!run ||
			links.some(
				(l) =>
					((l.abHow | l.baHow) & BY_PROBE) !== 0 &&
					byId[l.a].lineId === line.id &&
					byId[l.b].lineId === line.id
			);
	}

	const places: Record<string, { x: number; y: number }> = {};
	for (const place of data.positions ?? []) {
		const sn = place.sn >>> 0;
		places[sn === GATEWAY_SN ? GATEWAY_NODE : String(sn)] = { x: place.x, y: place.y };
	}

	const model: SurveyModel = { modules, links, lines, byId, places, weak: {}, withoutModule };
	model.weak = weakSpots(model);
	return model;
}

/**
 * Weak spots of the alarm lines.
 *
 * A line passes an alarm on from module to module, so only links in both directions between
 * modules of the same line count. Marked is a smoke detector
 * - whose alarm reaches no module the gateway hears,
 * - that has no link to its line,
 * - without which its line falls apart, or
 * - that asked again and again who hears it in the last line test: a module asks until it gets
 *   an answer.
 * Lines that were never surveyed are left alone: without a line test nothing is known about them.
 */
export function weakSpots(model: SurveyModel): Record<string, string> {
	const { modules, links, byId } = model;
	const near: Record<string, string[]> = {};
	modules.forEach((m) => (near[m.id] = []));
	for (const link of links) {
		if (link.both && sameLine(byId[link.a], byId[link.b])) {
			near[link.a].push(link.b);
			near[link.b].push(link.a);
		}
	}
	/** The modules `start` reaches when one module is gone */
	const group = (start: string, without: string | null): Set<string> => {
		const seen = new Set([start]);
		const queue = [start];
		while (queue.length) {
			for (const other of near[queue.pop()!]) {
				if (other !== without && !seen.has(other)) {
					seen.add(other);
					queue.push(other);
				}
			}
		}
		return seen;
	};

	const askedOften = (m: SurveyModule) =>
		`Asked ${m.asked} times who hears it in the last line test: the other smoke detectors did not ` +
		'answer it, or only after several tries.';

	const weak: Record<string, string> = {};
	for (const m of modules) {
		const line = lineOf(model, m);
		if (!line || !line.surveyed) continue;
		if (m.asked >= ASKED_WEAK) weak[m.id] = askedOften(m); // unless a rule below says more

		// its alarm has to reach a module the gateway hears, itself included
		if (![...group(m.id, null)].some((id) => byId[id].rssi !== null)) {
			weak[m.id] = 'The gateway hears neither this smoke detector nor one that passes its alarm on.';
			continue;
		}
		const mates = modules.filter((o) => o.id !== m.id && sameLine(o, m));
		if (!mates.length) continue;
		if (!near[m.id].length) {
			weak[m.id] = 'No link to another smoke detector of its alarm line.';
			continue;
		}
		const parts: Set<string>[] = [];
		for (const other of near[m.id]) {
			if (!parts.some((part) => part.has(other))) parts.push(group(other, m.id));
		}
		if (parts.length < 2) continue;
		parts.sort((p, q) => q.size - p.size);
		const cut = parts
			.slice(1)
			.flatMap((part) => [...part])
			.map((id) => byId[id].name)
			.sort();
		weak[m.id] =
			`If this smoke detector fails, ${cut.join(', ')} ${cut.length === 1 ? 'loses' : 'lose'} ` +
			'the link to the rest of the alarm line.';
	}
	return weak;
}

/** What is on screen: modules and links after the switches. */
export function buildView(model: SurveyModel, filter: SurveyFilter): SurveyView {
	const modules = model.modules.filter(
		(m) => (m.known || filter.unknown) && (filter.line === 'all' || m.lineId === filter.line)
	);
	const byId: Record<string, SurveyModule> = {};
	modules.forEach((m) => (byId[m.id] = m));
	const all = model.links.filter((l) => byId[l.a] && byId[l.b]);
	const links = filter.links ? all : [];
	const flagged: Record<string, string> = {};
	if (filter.mark) {
		for (const m of modules) if (model.weak[m.id]) flagged[m.id] = model.weak[m.id];
	}
	return { model, modules, links, all, byId, flagged };
}

/** Registered first, then by alarm line and name. */
export function ordered(view: SurveyView): SurveyModule[] {
	return [...view.modules].sort(
		(p, q) =>
			(p.known === q.known ? 0 : p.known ? -1 : 1) ||
			p.lineId - q.lineId ||
			p.name.localeCompare(q.name)
	);
}

/**
 * The standard arrangement: rings by distance to the gateway.
 *
 * Ring 1: heard by the gateway. Ring 2: a module of the same alarm line that hears a module of
 * ring 1 and is heard by it - the way an alarm takes, passed on inside its line. And so on;
 * what has no way to the gateway comes last.
 */
export function ringPositions(view: SurveyView): Record<string, { x: number; y: number }> {
	const near: Record<string, string[]> = {};
	view.modules.forEach((m) => (near[m.id] = []));
	for (const link of view.all) {
		if (link.both && sameLine(view.byId[link.a], view.byId[link.b])) {
			near[link.a].push(link.b);
			near[link.b].push(link.a);
		}
	}
	const ring: Record<string, number> = {};
	const angle: Record<string, number> = {};
	const pos: Record<string, { x: number; y: number }> = { [GATEWAY_NODE]: { x: 0, y: 0 } };

	let front = ordered(view)
		.filter((m) => m.rssi !== null)
		.map((m) => m.id);
	let depth = 1;
	front.forEach((id, i) => {
		ring[id] = 1;
		angle[id] = -Math.PI / 2 + (2 * Math.PI * i) / front.length;
	});
	const rings: string[][] = front.length ? [front] : [];
	while (front.length) {
		const next: string[] = [];
		for (const id of front) {
			for (const other of near[id]) {
				if (!(other in ring)) {
					ring[other] = depth + 1;
					next.push(other);
				}
			}
		}
		// a module sits near the modules of the ring before it that it hears
		for (const id of next) {
			const parents = near[id].filter((o) => ring[o] === depth);
			angle[id] = Math.atan2(
				parents.reduce((s, o) => s + Math.sin(angle[o]), 0),
				parents.reduce((s, o) => s + Math.cos(angle[o]), 0)
			);
		}
		if (next.length) rings.push(next);
		front = next;
		depth++;
	}
	const lost = ordered(view)
		.filter((m) => !(m.id in ring))
		.map((m) => m.id);
	if (lost.length) {
		// Nothing heard at all yet: a full circle. Otherwise a fan at the far side.
		const spread = rings.length ? Math.min(0.25, (Math.PI * 1.2) / lost.length) : (2 * Math.PI) / lost.length;
		lost.forEach((id, i) => (angle[id] = Math.PI / 2 + (i - (lost.length - 1) / 2) * spread));
		rings.push(lost);
	}
	// the stage is wider than high: turn the map so that its far end points to the right
	if (rings.length > 1) {
		const far = rings[rings.length - 1];
		const turn = Math.atan2(
			far.reduce((s, id) => s + Math.sin(angle[id]), 0),
			far.reduce((s, id) => s + Math.cos(angle[id]), 0)
		);
		Object.keys(angle).forEach((id) => (angle[id] -= turn));
	}
	let r = 0;
	for (const ids of rings) {
		r = Math.max(r + 115, (ids.length * 80) / (2 * Math.PI)); // room for the labels of a full ring
		const minGap = 80 / r;
		const sorted = [...ids].sort((p, q) => angle[p] - angle[q]);
		for (let pass = 0; pass < 40; pass++) {
			for (let i = 1; i < sorted.length; i++) {
				const gap = angle[sorted[i]] - angle[sorted[i - 1]];
				if (gap < minGap) {
					const push = (minGap - gap) / 2;
					angle[sorted[i - 1]] -= push;
					angle[sorted[i]] += push;
				}
			}
		}
		sorted.forEach((id) => (pos[id] = { x: r * Math.cos(angle[id]), y: r * Math.sin(angle[id]) }));
	}
	return pos;
}

/** The rings, and over them the places set by hand: a detector found later starts in its ring. */
export function positions(view: SurveyView): Record<string, { x: number; y: number }> {
	return { ...ringPositions(view), ...view.model.places };
}

export function nodeTip(view: SurveyView, id: string): string {
	if (id === GATEWAY_NODE) return 'Genius Gateway';
	const m = view.byId[id];
	if (!m) return '';
	const state = stateText(m);
	return (
		`${m.name} - radio module ${m.sn} - ${lineText(view.model, m)} - ${gatewayLinkText(m)}` +
		(state ? ' - ' + state : '')
	);
}

/**
 * What is known about the direction nobody reported for a link heard one way only.
 *
 * After the modules asked each other, a missing direction means "does not hear". A packet passed
 * on or a confirmation of the radio link supervision tells about its own direction only.
 */
export function otherWayKnown(link: SurveyLink): boolean {
	return ((link.ab ? link.abHow : link.baHow) & BY_PROBE) !== 0;
}

export function linkTip(view: SurveyView, link: SurveyLink, nowMs: number = Date.now()): string {
	const a = view.byId[link.a].name;
	const b = view.byId[link.b].name;
	if (link.both) return `${a} and ${b} hear each other - seen ${seenText(link.seen, nowMs)}`;

	const parts: string[] = [];
	if (link.abMissing !== null)
		parts.push(`${a} reported ${b} as missing (${seenText(link.abMissing, nowMs)})`);
	if (link.baMissing !== null)
		parts.push(`${b} reported ${a} as missing (${seenText(link.baMissing, nowMs)})`);
	if (link.ab || link.ba) {
		const hears = link.ab ? `${a} hears ${b}` : `${b} hears ${a}`;
		const other = link.missing
			? ''
			: otherWayKnown(link)
				? ', not the other way round'
				: '; the other direction is not known';
		parts.push(`${hears}${other} - seen ${seenText(link.seen, nowMs)}`);
	}
	return parts.join(' - ');
}

/** One line of numbers under the map. */
export function statsText(view: SurveyView): string {
	const own = view.modules.filter((m) => m.known).length;
	const unknown = view.modules.length - own;
	const heard = view.modules.filter((m) => m.rssi !== null).length;
	const linked = view.all.filter((l) => l.ab || l.ba);
	const oneWay = linked.filter((l) => !l.both).length;
	const missing = view.all.filter((l) => l.missing).length;
	const marked = Object.keys(view.flagged).length;
	return (
		`${own} smoke detector${own === 1 ? '' : 's'}` +
		(unknown ? ` + ${unknown} unknown` : '') +
		` · the gateway hears ${heard} · ${linked.length} link${linked.length === 1 ? '' : 's'} between them` +
		(linked.length ? ` (${oneWay} in one direction only)` : '') +
		(missing ? ` · ${missing} reported missing` : '') +
		(marked ? ` · ${marked} weak spot${marked === 1 ? '' : 's'}` : '')
	);
}
