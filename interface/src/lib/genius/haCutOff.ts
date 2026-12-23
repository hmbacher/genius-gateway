/**
 * Removing something while Home Assistant cannot be told.
 *
 * The gateway tells Home Assistant over MQTT that a smoke detector or an alarm line is gone. With
 * the integration on and MQTT switched on but the broker not connected, it cannot. It makes up for
 * it after the next connect: it clears what the broker still holds for detectors and lines it no
 * longer has. One case is left out - with no detector (or no line) left on the gateway nothing is
 * cleared, as an emptied list cannot be told from a lost one. Then the device stays in Home
 * Assistant until it is removed there by hand.
 * So the pages ask first, name what stays behind and for how long, and leave the choice: abort and
 * try again once MQTT is connected, or go on.
 */
import { get } from 'svelte/store';
import { modals } from 'svelte-modals';
import { page } from '$app/state';
import { user } from '$lib/stores/user';
import { escapeHtml } from '$lib/genius/entityRename';
import InfoDialog from '$lib/components/InfoDialog.svelte';

const MAX_LISTED = 5;

function headers(): Record<string, string> {
	return {
		Authorization: page.data.features.security ? 'Bearer ' + get(user).bearer_token : 'Basic',
		'Content-Type': 'application/json'
	};
}

async function ask(path: string): Promise<Record<string, unknown> | null> {
	try {
		const response = await fetch(path, { method: 'GET', headers: headers() });
		return response.status === 200 ? await response.json() : null;
	} catch {
		return null;
	}
}

/**
 * Whether Home Assistant cannot be told right now: the integration is on, MQTT is switched on, and
 * the broker is not connected. With MQTT switched off nobody waits for Home Assistant - no warning.
 * If the gateway does not answer, the answer is no: the action itself will fail and say so.
 */
export async function homeAssistantCutOff(): Promise<boolean> {
	const [ha, mqtt] = await Promise.all([ask('/rest/haSettings'), ask('/rest/mqttStatus')]);
	return ha?.enabled === true && mqtt?.enabled === true && mqtt?.connected === false;
}

function listed(names: string[]): string {
	const shown = names.slice(0, MAX_LISTED).map((n) => `<strong>${escapeHtml(n)}</strong>`);
	const more = names.length > MAX_LISTED ? ` and ${names.length - MAX_LISTED} more` : '';
	return shown.join(', ') + more;
}

/** How long Home Assistant keeps what was removed: until the next connect, or until it is removed by hand. */
function kept(kind: string, names: string[], remaining: number): string {
	const one = names.length === 1;
	const what = `the ${kind}${one ? '' : 's'} ${listed(names)}`;
	return remaining > 0
		? `keeps ${what} until the gateway is connected again and removes ${one ? 'it' : 'them'} there`
		: `keeps ${what} until you remove ${one ? 'it' : 'them'} there by hand - with no ${kind} left, the gateway clears nothing`;
}

/**
 * The warning for a confirmation dialog, as HTML: what Home Assistant will keep, and what to do.
 *
 * @param kind      what is removed, in the singular ("smoke detector", "alarm line")
 * @param names     what would stay behind in Home Assistant
 * @param remaining how many of the kind the gateway has afterwards
 */
export function cutOffWarning(kind: string, names: string[], remaining: number): string {
	return (
		`<div class="alert alert-warning mt-3 p-2 text-sm block" data-testid="ha-cut-off-warning">` +
		`<strong>Home Assistant cannot be told right now</strong> - the MQTT connection is down. ` +
		`It ${kept(kind, names, remaining)}. Abort and try again once MQTT is connected, or go on.</div>`
	);
}

/**
 * Said afterwards, when the gateway reports that Home Assistant was not told ("haInformed": false)
 * although the page had no reason to warn before - the connection went down in between.
 *
 * @param remaining how many of the kind the gateway has now
 */
export function tellNotInformed(kind: string, names: string[], remaining: number) {
	modals.open(InfoDialog, {
		title: 'Home Assistant was not told',
		message: `The MQTT connection was down: Home Assistant ${kept(kind, names, remaining)}.`,
		variant: 'warning',
		onDismiss: () => modals.close()
	});
}
