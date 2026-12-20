/**
 * REST helpers shared by the smoke-detector pages: the request headers and the calls for the
 * alarm-line set.
 */
import { get } from 'svelte/store';
import { page } from '$app/state';
import { user } from '$lib/stores/user';
import { notifications } from '$lib/components/toasts/notifications';
import type { AlarmLines } from '$lib/types/models';
import { jsonDateReviver } from '$lib/utils/misc';

export function authHeaders(): Record<string, string> {
	return {
		Authorization: page.data.features.security ? 'Bearer ' + get(user).bearer_token : 'Basic',
		'Content-Type': 'application/json'
	};
}

/** Fetch the full alarm-line set (null on failure). */
export async function fetchAlarmLines(): Promise<AlarmLines | null> {
	try {
		const response = await fetch('/rest/alarm-lines', {
			method: 'GET',
			headers: authHeaders()
		});
		return JSON.parse(await response.text(), jsonDateReviver) as AlarmLines;
	} catch (error) {
		console.error('Error fetching alarm lines:', error);
		return null;
	}
}

/** Fetch the IDs of the registered alarm lines of the gateway (empty on failure). */
export async function fetchRegisteredLineIds(): Promise<number[]> {
	const alarmLines = await fetchAlarmLines();
	return alarmLines ? alarmLines.lines.filter((l) => l.registered).map((l) => l.id >>> 0) : [];
}

/** Persist the alarm-line set. Returns true on success. */
export async function postAlarmLines(alarmLines: AlarmLines, done = 'Alarm line added.'): Promise<boolean> {
	try {
		const response = await fetch('/rest/alarm-lines', {
			method: 'POST',
			headers: authHeaders(),
			body: JSON.stringify(alarmLines)
		});
		if (response.status === 200) {
			notifications.success(done, 3000);
			return true;
		}
		notifications.error('Updating alarm lines failed.', 3000);
		return false;
	} catch (error) {
		console.error('Error:', error);
		notifications.error('Failed to add alarm line.', 3000);
		return false;
	}
}
