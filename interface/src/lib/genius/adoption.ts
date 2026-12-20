/**
 * Adoption of an alarm line.
 *
 * An alarm line the gateway heard, or one that was created or imported, is not one of the gateway:
 * it sends nothing for it. It becomes one by adoption - after the adoption was started, a line test
 * or a network test has to be started at one of the smoke detectors of the line. The gateway
 * recognises it, registers the line and ends the test.
 */
import { get } from 'svelte/store';
import { page } from '$app/state';
import { user } from '$lib/stores/user';
import type { AlarmLine } from '$lib/types/models';

export type AdoptionState = {
	active: boolean;
	state: 'idle' | 'waiting' | 'ending';
	lineId: number;
	secondsLeft: number;
};

/** What the gateway tells over the event socket (`alarm-line-adoption`) */
export type AdoptionEvent = {
	lineId: number;
	state: 'waiting' | 'adopted' | 'expired' | 'cancelled';
	secondsLeft: number;
};

export const ADOPTION_EVENT = 'alarm-line-adoption';

function headers(): Record<string, string> {
	return {
		Authorization: page.data.features.security ? 'Bearer ' + get(user).bearer_token : 'Basic',
		'Content-Type': 'application/json'
	};
}

/** Start the adoption of a line: the seconds the gateway waits, or why it does not. */
export async function startAdoption(
	lineId: number
): Promise<{ ok: true; secondsLeft: number } | { ok: false; reason: string }> {
	try {
		const response = await fetch('/rest/alarm-lines/adopt', {
			method: 'POST',
			headers: headers(),
			body: JSON.stringify({ lineId })
		});
		const answer = await response.json().catch(() => ({}));
		if (response.status === 200 && answer.success === true)
			return { ok: true, secondsLeft: answer.secondsLeft ?? 300 };
		return { ok: false, reason: answer.reason ?? `The gateway refused (HTTP ${response.status}).` };
	} catch {
		return { ok: false, reason: 'The gateway did not answer.' };
	}
}

/** End a waiting adoption. */
export async function cancelAdoption(): Promise<void> {
	try {
		await fetch('/rest/alarm-lines/adopt/cancel', { method: 'POST', headers: headers() });
	} catch {
		// the gateway ends it by itself when its time is up
	}
}

/** The adoption the gateway waits for, null if it did not answer. */
export async function adoptionState(): Promise<AdoptionState | null> {
	try {
		const response = await fetch('/rest/alarm-lines/adopt', { method: 'GET', headers: headers() });
		return response.status === 200 ? await response.json() : null;
	} catch {
		return null;
	}
}

/** Whether the gateway has the line as a registered one, null if it did not answer. */
export async function isLineRegistered(lineId: number): Promise<boolean | null> {
	try {
		const response = await fetch('/rest/alarm-lines', { method: 'GET', headers: headers() });
		if (response.status !== 200) return null;
		const lines: AlarmLine[] = (await response.json()).lines ?? [];
		return lines.some((line) => line.id === lineId && line.registered === true);
	} catch {
		return null;
	}
}

/** m:ss of a number of seconds */
export function minutesSeconds(seconds: number): string {
	const s = Math.max(0, Math.round(seconds));
	return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}
