import type { CC1101Status } from '$lib/types/models';

/** Times the radio can be switched off for, as offered in the web interface */
export const RADIO_OFF_DURATIONS: { seconds: number; label: string }[] = [
	{ seconds: 15 * 60, label: '15 minutes' },
	{ seconds: 30 * 60, label: '30 minutes' },
	{ seconds: 60 * 60, label: '1 hour' },
	{ seconds: 2 * 60 * 60, label: '2 hours' },
	{ seconds: 4 * 60 * 60, label: '4 hours' }
];

/**
 * Switches the radio off for a limited time, or on again.
 *
 * @param authorization Value of the Authorization header
 * @param on true: on again; false: off for `seconds`
 * @returns the radio status after the change
 * @throws Error with the reason the gateway gave (e.g. a smoke detector is alarming)
 */
export async function switchRadio(
	authorization: string,
	on: boolean,
	seconds?: number
): Promise<CC1101Status> {
	const response = await fetch('/rest/cc1101/radio', {
		method: 'POST',
		headers: { Authorization: authorization, 'Content-Type': 'application/json' },
		body: JSON.stringify(on ? { on: true } : { on: false, seconds })
	});
	let json: any = null;
	try {
		json = await response.json();
	} catch {
		// no body, or not JSON: the status code decides
	}
	if (!response.ok) {
		throw new Error(json?.reason ?? `The gateway refused (${response.status}).`);
	}
	return json as CC1101Status;
}

/** Remaining time as m:ss, from an hour on as h:mm:ss */
export function formatRemaining(seconds: number): string {
	const s = Math.max(0, Math.ceil(seconds));
	const hours = Math.floor(s / 3600);
	const minutes = Math.floor((s % 3600) / 60);
	const secs = String(s % 60).padStart(2, '0');
	return hours > 0
		? `${hours}:${String(minutes).padStart(2, '0')}:${secs}`
		: `${String(minutes).padStart(2, '0')}:${secs}`;
}
