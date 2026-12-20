/**
 * Adopt an alarm line from any page: the line is put on the list of the gateway if it is not
 * there yet (as one that is not registered), then the adoption dialog is opened.
 */
import { get } from 'svelte/store';
import { modals } from 'svelte-modals';
import { page } from '$app/state';
import { user } from '$lib/stores/user';
import { notifications } from '$lib/components/toasts/notifications';
import type { AlarmLine, AlarmLines } from '$lib/types/models';
import { AlarmLineAcquisition } from '$lib/types/enums';
import AdoptAlarmLine from '$lib/components/genius/AdoptAlarmLine.svelte';

function headers(): Record<string, string> {
	return {
		Authorization: page.data.features.security ? 'Bearer ' + get(user).bearer_token : 'Basic',
		'Content-Type': 'application/json'
	};
}

/** No alarm line: 0 (not assigned) and 0xFFFFFFFF (every line) */
function isAlarmLineId(lineId: number): boolean {
	return lineId >>> 0 !== 0 && lineId >>> 0 !== 0xffffffff;
}

/**
 * @param lineId      The alarm line
 * @param acquisition How the line was found, for a line the gateway does not list yet
 * @returns Once the dialog is closed: whether the alarm line is registered now - also when it
 *          was already.
 */
export async function adoptAlarmLine(
	lineId: number,
	acquisition: AlarmLineAcquisition = AlarmLineAcquisition.SignalProbe
): Promise<boolean> {
	if (!isAlarmLineId(lineId)) return false;
	const id = lineId >>> 0;

	let lines: AlarmLine[];
	try {
		const response = await fetch('/rest/alarm-lines', { method: 'GET', headers: headers() });
		if (response.status !== 200) throw new Error(`HTTP ${response.status}`);
		lines = ((await response.json()) as AlarmLines).lines ?? [];
	} catch {
		notifications.error('Could not load alarm lines.', 3000);
		return false;
	}

	let line = lines.find((l) => l.id >>> 0 === id);
	if (line?.registered) return true;

	if (!line) {
		const added = { id, name: `Line ${id}`, created: new Date(), acquisition };
		try {
			const response = await fetch('/rest/alarm-lines', {
				method: 'POST',
				headers: headers(),
				body: JSON.stringify({ lines: [...lines, added] })
			});
			if (response.status !== 200) throw new Error(`HTTP ${response.status}`);
			lines = ((await response.json()) as AlarmLines).lines ?? [];
			line = lines.find((l) => l.id >>> 0 === id);
		} catch {
			notifications.error('Failed to add alarm line.', 3000);
			return false;
		}
		if (!line) return false;
	}

	return new Promise<boolean>((resolve) => {
		modals.open(AdoptAlarmLine, {
			lineId: id,
			lineName: line.name,
			onClosed: (adopted: boolean) => resolve(adopted)
		});
	});
}
