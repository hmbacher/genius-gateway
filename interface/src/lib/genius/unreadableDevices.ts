import { modals } from 'svelte-modals';
import InfoDialog from '$lib/components/InfoDialog.svelte';
import { escapeHtml } from '$lib/genius/entityRename';

/** A smoke detector whose file the gateway could not read at its start */
export type UnreadableDevice = { id: number; label: string };

/** The text of the notice (HTML: the labels hold what the user typed as location) */
export function unreadableDevicesHtml(devices: UnreadableDevice[]): string {
	const one = devices.length === 1;
	const items = devices
		.map((device) => `<li>${escapeHtml(device.label || 'Smoke detector (id ' + device.id + ')')}</li>`)
		.join('');
	return (
		`At its start the gateway could not read the stored data of ` +
		`${one ? 'this smoke detector' : 'these ' + devices.length + ' smoke detectors'}:` +
		`<ul class="my-2 list-disc ps-6 font-semibold">${items}</ul>` +
		`${one ? 'It is' : 'They are'} no longer in the list of smoke detectors. ` +
		`Add ${one ? 'it' : 'them'} again, or import a backup of the smoke detectors.`
	);
}

/**
 * The gateway keeps a file per smoke detector. A file that cannot be read at the start costs that
 * one detector - and nobody would notice until it is missed. So administrators are told, until
 * one of them has confirmed it.
 */
export async function checkUnreadableDevices(authorization: string) {
	try {
		const response = await fetch('/rest/gateway-devices/unreadable', {
			headers: { Authorization: authorization }
		});
		if (response.status !== 200) return;
		const devices: UnreadableDevice[] = (await response.json()).devices ?? [];
		if (devices.length === 0) return;
		modals.open(InfoDialog, {
			title: devices.length === 1 ? 'Smoke detector lost' : 'Smoke detectors lost',
			message: unreadableDevicesHtml(devices),
			variant: 'error',
			onDismiss: async () => {
				modals.close();
				await fetch('/rest/gateway-devices/unreadable/acknowledge', {
					method: 'POST',
					headers: { Authorization: authorization }
				});
			}
		});
	} catch (error) {
		console.error('Error fetching the unreadable smoke detectors:', error);
	}
}
