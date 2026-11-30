import type { CC1101RadioState, CC1101RadioMode, CC1101Status } from '$lib/types/models';

export function createCC1101Status() {
	let state: CC1101RadioState = $state('unconfigured');
	let mode: CC1101RadioMode = $state('idle');
	let configured: boolean = $state(false);
	let loaded: boolean = $state(false);
	// When the radio comes back by itself (Date.now() time base); 0 while it is not switched off.
	// The gateway reports the seconds that are left, so the clocks need not agree.
	let offUntil: number = $state(0);

	return {
		get state() {
			return state;
		},
		get mode() {
			return mode;
		},
		get configured() {
			return configured;
		},
		get loaded() {
			return loaded;
		},
		/** The radio is switched off for a limited time: nothing is received, nothing is sent */
		get off() {
			return loaded && mode === 'off';
		},
		get offUntil() {
			return offUntil;
		},
		set(status: CC1101Status) {
			state = status.state;
			mode = status.mode ?? 'idle';
			configured = status.configured;
			offUntil = status.mode === 'off' ? Date.now() + (status.offRemaining ?? 0) * 1000 : 0;
			loaded = true;
		}
	};
}

export const cc1101Status = createCC1101Status();
