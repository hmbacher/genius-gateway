import { modals } from 'svelte-modals';
import InfoDialog from '$lib/components/InfoDialog.svelte';
import ConfirmDialog from '$lib/components/ConfirmDialog.svelte';
import { notifications } from '$lib/components/toasts/notifications';
import Cancel from '~icons/tabler/x';
import Separate from '~icons/tabler/arrows-split-2';
import { escapeHtml } from '$lib/genius/entityRename';

/** A smoke detector or alarm line that another gateway publishes to Home Assistant as well */
export type HaConflict = {
	id: string;
	/** Its name in Home Assistant */
	name: string;
	/** Its area in Home Assistant: the location of a smoke detector */
	area: string;
	/** The other gateway, as it is known to Home Assistant */
	other: string;
	/** Seconds since that gateway was last seen to publish it */
	seconds: number;
};

export type HaConflicts = { unseen: boolean; conflicts: HaConflict[] };

const MAX_LISTED = 8;

/** What a user knows the device by */
export function conflictLabel(conflict: HaConflict): string {
	const name = conflict.name || conflict.id;
	return conflict.area ? `${name} (${conflict.area})` : name;
}

/** The other gateways, each once */
export function otherGateways(conflicts: HaConflict[]): string[] {
	return [...new Set(conflicts.map((conflict) => conflict.other).filter((other) => other !== ''))];
}

/** The text of the notice (HTML: the labels hold what the user typed as location or line name) */
export function haConflictsHtml(conflicts: HaConflict[]): string {
	const others = otherGateways(conflicts);
	const who =
		others.length === 0
			? 'Another gateway'
			: others.length === 1
				? `Another gateway (<span class="font-mono">${escapeHtml(others[0])}</span>)`
				: `Other gateways (${others.map((other) => `<span class="font-mono">${escapeHtml(other)}</span>`).join(', ')})`;
	const items = conflicts
		.slice(0, MAX_LISTED)
		.map((conflict) => `<li>${escapeHtml(conflictLabel(conflict))}</li>`)
		.join('');
	const more =
		conflicts.length > MAX_LISTED ? `<li class="font-normal">and ${conflicts.length - MAX_LISTED} more</li>` : '';
	const one = conflicts.length === 1;
	return (
		`${who} ${others.length > 1 ? 'publish' : 'publishes'} ${one ? 'this' : 'these'} to Home Assistant as well:` +
		`<ul class="my-2 list-disc ps-6 font-semibold">${items}${more}</ul>` +
		`Home Assistant follows only one of the gateways for ${one ? 'it' : 'them'}: an alarm or a state that ` +
		`only the other gateway receives does not arrive there.` +
		`<p class="mt-2">To end this, use <strong>Separate devices of this gateway</strong> on one of the gateways, ` +
		`under Connections &gt; MQTT &gt; Home Assistant Integration.</p>`
	);
}

/**
 * Ask, then give this gateway devices of its own in Home Assistant. There is no way back in the
 * web interface, and Home Assistant creates what it followed this gateway for anew - so the
 * question says what that costs.
 */
export function confirmSeparateDevices(authorization: string, onDone: () => void | Promise<void>) {
	modals.open(ConfirmDialog, {
		title: 'Separate devices of this gateway',
		message:
			'The smoke detectors and alarm lines of this gateway become devices of their own in Home Assistant, ' +
			'next to those of the other gateway.' +
			'<p class="mt-2">Where Home Assistant has followed this gateway so far, they are removed and added ' +
			'again: what was set for them there - areas, names, entity IDs - is lost, and automations, scripts ' +
			'and dashboards that use them must be updated.</p>' +
			'<p class="mt-2">This cannot be undone in the web interface.</p>',
		labels: {
			cancel: { label: 'Cancel', icon: Cancel },
			confirm: { label: 'Separate', icon: Separate }
		},
		onConfirm: async () => {
			modals.close();
			try {
				const response = await fetch('/rest/haConflicts/separate', {
					method: 'POST',
					headers: { Authorization: authorization }
				});
				if (response.status === 200) {
					notifications.success('The devices of this gateway are being separated in Home Assistant.', 5000);
				} else {
					notifications.error('Separating the devices failed.', 5000);
				}
			} catch (error) {
				console.error('Error separating the devices:', error);
				notifications.error('Separating the devices failed.', 5000);
			}
			await onDone();
		}
	});
}

export async function fetchHaConflicts(authorization: string): Promise<HaConflicts | null> {
	try {
		const response = await fetch('/rest/haConflicts', { headers: { Authorization: authorization } });
		return response.status === 200 ? await response.json() : null;
	} catch (error) {
		console.error('Error fetching the Home Assistant conflicts:', error);
		return null;
	}
}

/**
 * Two gateways that publish the same smoke detector or alarm line overwrite each other in Home
 * Assistant, and nothing there shows it. So administrators are told, until one of them has
 * confirmed it.
 */
export async function checkHaConflicts(authorization: string) {
	const answer = await fetchHaConflicts(authorization);
	if (!answer || !answer.unseen || answer.conflicts.length === 0) return;
	modals.open(InfoDialog, {
		title: 'Home Assistant: two gateways publish the same devices',
		message: haConflictsHtml(answer.conflicts),
		variant: 'warning',
		onDismiss: async () => {
			modals.close();
			await fetch('/rest/haConflicts/acknowledge', {
				method: 'POST',
				headers: { Authorization: authorization }
			});
		}
	});
}
