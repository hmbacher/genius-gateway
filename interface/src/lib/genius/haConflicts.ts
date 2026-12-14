import { modals } from 'svelte-modals';
import InfoDialog from '$lib/components/InfoDialog.svelte';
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
		`<p class="mt-2">On one of the gateways, switch on <strong>Separate devices for this gateway</strong> ` +
		`under Connections &gt; MQTT &gt; Home Assistant Integration.</p>`
	);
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
