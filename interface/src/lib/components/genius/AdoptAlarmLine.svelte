<script lang="ts">
	import { modals, onBeforeClose, type ModalProps } from 'svelte-modals';
	import { focusTrap } from 'svelte-focus-trap';
	import { fly } from 'svelte/transition';
	import { onDestroy, onMount } from 'svelte';
	import { socket } from '$lib/stores/socket';
	import {
		ADOPTION_EVENT,
		adoptionState,
		cancelAdoption,
		isLineRegistered,
		minutesSeconds,
		startAdoption,
		type AdoptionEvent
	} from '$lib/genius/adoption';
	import SpinnerSmall from '$lib/components/SpinnerSmall.svelte';
	import Adopt from '~icons/tabler/home-plus';
	import Proof from '~icons/tabler/shield-lock';
	import Cancel from '~icons/tabler/x';
	import Check from '~icons/tabler/check';
	import Retry from '~icons/tabler/refresh';
	import Done from '~icons/tabler/circle-check';
	import Failed from '~icons/tabler/alert-circle';

	// provided by <Modals />

	interface Props extends ModalProps {
		/** The line to adopt */
		lineId: number;
		/** Its name as the page shows it */
		lineName: string;
		/** Called when the dialog is closed: whether the line was adopted */
		onClosed?: (adopted: boolean) => void;
	}

	let { isOpen, lineId, lineName, onClosed }: Props = $props();

	type Phase = 'starting' | 'waiting' | 'adopted' | 'expired' | 'refused';
	let phase = $state<Phase>('starting');
	let reason = $state('');
	let secondsLeft = $state(0);

	let tick: ReturnType<typeof setInterval> | undefined;
	let poll: ReturnType<typeof setInterval> | undefined;
	let unsubscribe: (() => void) | undefined;

	function stopTimers() {
		if (tick) clearInterval(tick);
		if (poll) clearInterval(poll);
		tick = poll = undefined;
	}

	async function start() {
		phase = 'starting';
		reason = '';
		const answer = await startAdoption(lineId);
		if (!answer.ok) {
			reason = answer.reason;
			phase = 'refused';
			return;
		}
		secondsLeft = answer.secondsLeft;
		phase = 'waiting';
		stopTimers();
		tick = setInterval(() => {
			if (secondsLeft > 0) secondsLeft -= 1;
		}, 1000);
		// The events tell it at once; asked as well, should the event connection be down
		poll = setInterval(look, 3000);
	}

	async function look() {
		if (phase !== 'waiting') return;
		const state = await adoptionState();
		if (state === null || phase !== 'waiting') return;
		if (state.active && state.lineId === lineId && state.state === 'waiting') {
			secondsLeft = state.secondsLeft;
			return;
		}
		// Not waiting for this line any more: adopted, or its time is up
		const registered = await isLineRegistered(lineId);
		if (registered === null || phase !== 'waiting') return;
		ended(registered ? 'adopted' : 'expired');
	}

	function ended(result: 'adopted' | 'expired') {
		stopTimers();
		phase = result;
	}

	onMount(() => {
		unsubscribe = socket.on<AdoptionEvent>(ADOPTION_EVENT, (event) => {
			if (event.lineId !== lineId || phase !== 'waiting') return;
			if (event.state === 'adopted') ended('adopted');
			else if (event.state === 'expired') ended('expired');
			else if (event.state === 'cancelled') close(false);
		});
		start();
	});

	onDestroy(() => {
		stopTimers();
		unsubscribe?.();
	});

	// Closed once: while the gateway is told that the adoption ends, its event about that arrives
	// and asks for the same - a second close would take the dialog below with it
	let closed = false;

	async function close(tellGateway = true) {
		if (closed) return;
		closed = true;
		const waiting = phase === 'waiting' || phase === 'starting';
		stopTimers();
		// Closing the dialog ends the adoption
		if (waiting && tellGateway) await cancelAdoption();
		byButton = true;
		modals.close();
		onClosed?.(phase === 'adopted');
	}

	// Only its buttons close the dialog: a click beside it would leave the gateway waiting, or end
	// the wait of someone on the way to a smoke detector
	let byButton = false;
	onBeforeClose(() => byButton);

	const titleId = `adopt-alarm-line-title-${Math.random().toString(36).slice(2)}`;
</script>

{#if isOpen}
	<div
		role="dialog"
		aria-modal="true"
		aria-labelledby={titleId}
		data-testid="adopt-dialog"
		data-phase={phase}
		class="pointer-events-none fixed inset-0 z-50 flex items-center justify-center p-4"
		transition:fly={{ y: 50 }}
		use:focusTrap
	>
		<div
			class="rounded-box bg-base-100 shadow-secondary/30 pointer-events-auto flex max-h-full w-full max-w-md flex-col justify-between overflow-y-auto overscroll-contain p-4 shadow-lg *:shrink-0 md:w-[28rem]"
		>
			<h2 id={titleId} class="text-base-content flex items-center gap-2 text-start text-2xl font-bold">
				<Adopt class="text-primary h-7 w-7 flex-shrink-0" />Adopt alarm line
			</h2>
			<div class="divider my-2"></div>

			<div class="text-base-content flex flex-col gap-3 text-start">
				<p>
					<strong>{lineName}</strong> <span class="text-base-content/50">#{lineId}</span>
				</p>

				{#if phase === 'starting'}
					<div class="flex items-center gap-2"><SpinnerSmall /><span>Starting …</span></div>
				{:else if phase === 'waiting'}
					<div
						class="border-primary/25 bg-primary/10 rounded-box flex items-start gap-3 border p-3"
						data-testid="adopt-proof"
					>
						<Proof class="text-primary mt-0.5 h-6 w-6 flex-shrink-0" />
						<div class="flex flex-col gap-2">
							<p>
								To prove that the smoke detectors of this alarm line are in your hands, start a
								<strong>line test</strong> or a <strong>network test</strong> at one of them now.
							</p>
							<p>The gateway adopts the alarm line when it hears the test, and ends the test.</p>
						</div>
					</div>
					<div class="bg-base-200 rounded-box flex items-center gap-3 p-3" data-testid="adopt-waiting">
						<SpinnerSmall />
						<span>Waiting for the test</span>
						<span class="ml-auto font-mono text-lg tabular-nums" data-testid="adopt-countdown"
							>{minutesSeconds(secondsLeft)}</span
						>
					</div>
				{:else if phase === 'adopted'}
					<div class="flex items-start gap-2" data-testid="adopt-result">
						<Done class="text-success mt-0.5 h-6 w-6 flex-shrink-0" />
						<span>The alarm line is adopted. The gateway ends the test.</span>
					</div>
				{:else if phase === 'expired'}
					<div class="flex items-start gap-2" data-testid="adopt-result">
						<Failed class="text-warning mt-0.5 h-6 w-6 flex-shrink-0" />
						<span>No test of this alarm line was heard in time. The alarm line is not adopted.</span>
					</div>
				{:else}
					<div class="flex items-start gap-2" data-testid="adopt-result">
						<Failed class="text-error mt-0.5 h-6 w-6 flex-shrink-0" />
						<span>The adoption could not be started: {reason}</span>
					</div>
				{/if}
			</div>

			<div class="divider my-2"></div>
			<div class="flex justify-end gap-2">
				{#if phase === 'expired' || phase === 'refused'}
					<button class="btn btn-primary text-primary-content inline-flex items-center" onclick={start} type="button">
						<Retry class="mr-2 h-5 w-5" /><span>Try again</span>
					</button>
				{/if}
				{#if phase === 'adopted'}
					<button class="btn btn-primary text-primary-content inline-flex items-center" onclick={() => close()} type="button">
						<Check class="mr-2 h-5 w-5" /><span>Close</span>
					</button>
				{:else}
					<button class="btn btn-neutral text-neutral-content inline-flex items-center" onclick={() => close()} type="button">
						<Cancel class="mr-2 h-5 w-5" /><span>{phase === 'waiting' || phase === 'starting' ? 'Cancel' : 'Close'}</span>
					</button>
				{/if}
			</div>
		</div>
	</div>
{/if}
