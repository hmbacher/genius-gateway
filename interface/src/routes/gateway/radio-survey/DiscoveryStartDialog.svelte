<script lang="ts">
	import { modals, type ModalProps } from 'svelte-modals';
	import { focusTrap } from 'svelte-focus-trap';
	import { fly } from 'svelte/transition';
	import Radar from '~icons/tabler/radar';
	import Cancel from '~icons/tabler/x';
	import Start from '~icons/tabler/player-play';
	import Silent from '~icons/tabler/volume-off';
	import Audible from '~icons/tabler/volume';
	import Clock from '~icons/tabler/clock';
	import ListCheck from '~icons/tabler/list-check';
	import SmokeDetector from '~icons/custom-icons/smoke-detector-m';

	interface Props extends ModalProps {
		/** The radio is switched off */
		radioOff: boolean;
		/** A smoke detector is alarming */
		alarming: boolean;
		/** No alarm line is registered */
		noLines: boolean;
		/** Start it; resolves to the reason if the gateway refused */
		onStart: () => Promise<string | null>;
		/** Go to the page Smoke Detectors */
		onSmokeDetectors: () => void;
	}

	let { isOpen, radioOff, alarming, noLines, onStart, onSmokeDetectors }: Props = $props();

	let starting = $state(false);
	let refused = $state<string | null>(null);

	async function start() {
		starting = true;
		refused = await onStart();
		starting = false;
		if (refused === null) modals.close();
	}

	const titleId = `discovery-start-title-${Math.random().toString(36).slice(2)}`;
</script>

{#if isOpen}
	<div
		role="dialog"
		aria-modal="true"
		aria-labelledby={titleId}
		class="pointer-events-none fixed inset-0 z-50 flex items-center justify-center p-4"
		transition:fly={{ y: 50 }}
		use:focusTrap
		data-testid="discovery-start"
	>
		<div
			class="rounded-box bg-base-100 shadow-secondary/30 pointer-events-auto flex max-h-[85vh] w-full max-w-lg flex-col p-4 shadow-lg"
		>
			<h2 id={titleId} class="text-base-content flex items-center gap-2 text-start text-2xl font-bold">
				<Radar class="text-primary h-7 w-7 flex-shrink-0" />Find smoke detectors
			</h2>
			<div class="divider my-2"></div>
			<div class="min-h-0 flex-1 space-y-3 overflow-y-auto text-sm">
				<ol data-testid="discovery-stages">
					<li class="rounded-box border-info/30 bg-info/5 flex gap-3 border p-3" data-stage="silent">
						<div class="bg-info text-info-content grid h-12 w-12 shrink-0 place-items-center rounded-xl">
							<Silent class="h-7 w-7" />
						</div>
						<div class="min-w-0 grow">
							<div class="flex flex-wrap items-center justify-between gap-x-3">
								<span class="text-base-content/60 text-xs font-semibold tracking-wide uppercase">Stage 1</span>
								<span class="text-base-content/60 flex items-center gap-1 text-xs">
									<Clock class="h-3.5 w-3.5" />about 1 min
								</span>
							</div>
							<div class="flex flex-wrap items-center gap-2">
								<h3 class="text-base font-semibold">Signal Probe</h3>
								<span class="badge badge-sm badge-info">silent</span>
							</div>
							<p class="text-base-content/70 mt-0.5">Finds the smoke detectors in range and their alarm lines.</p>
						</div>
					</li>
					<li class="flex items-center gap-3 border border-transparent px-3" data-stage="choice">
						<div class="flex w-12 shrink-0 flex-col items-center">
							<span class="border-base-content/25 h-2.5 border-l-2 border-dashed"></span>
							<ListCheck class="text-primary my-0.5 h-5 w-5" />
							<span class="border-base-content/25 h-2.5 border-l-2 border-dashed"></span>
						</div>
						<span class="text-base-content/80"
							><strong>You choose</strong> the alarm lines to test, or skip the line tests.</span
						>
					</li>
					<li class="rounded-box border-warning/50 bg-warning/10 flex gap-3 border p-3" data-stage="audible">
						<div class="bg-warning text-warning-content grid h-12 w-12 shrink-0 place-items-center rounded-xl">
							<Audible class="h-7 w-7" />
						</div>
						<div class="min-w-0 grow">
							<div class="flex flex-wrap items-center justify-between gap-x-3">
								<span class="text-base-content/60 text-xs font-semibold tracking-wide uppercase">Stage 2</span>
								<span class="text-base-content/60 flex items-center gap-1 text-xs">
									<Clock class="h-3.5 w-3.5" />about 1½ min per alarm line
								</span>
							</div>
							<div class="flex flex-wrap items-center gap-2">
								<h3 class="text-base font-semibold">Line tests</h3>
								<span class="badge badge-sm badge-warning">audible</span>
							</div>
							<p class="text-base-content/70 mt-0.5">
								The smoke detectors of each chosen alarm line signal the test and report which of them hear
								each other.
							</p>
						</div>
					</li>
				</ol>
				{#if radioOff}
					<div class="alert alert-warning alert-soft" data-testid="discovery-start-radio-off">
						The radio is switched off. Switch it on first.
					</div>
				{:else if alarming}
					<div class="alert alert-error alert-soft" data-testid="discovery-start-alarm">
						A smoke detector is alarming. Start once the alarm is over.
					</div>
				{:else if noLines}
					<div class="alert alert-info alert-soft flex flex-col items-start gap-2" data-testid="discovery-start-no-lines">
						<span>
							No alarm line is registered yet. The smoke detectors of your neighbours answer as well, and a
							line test makes every smoke detector of the tested line signal it. Read out one of your smoke
							detectors first, acoustically on the page Smoke Detectors: it brings your alarm line along.
						</span>
						<button class="btn btn-sm" onclick={onSmokeDetectors}>
							<SmokeDetector class="h-4 w-4" /> Smoke Detectors
						</button>
					</div>
				{/if}
				{#if refused}
					<div class="alert alert-error alert-soft" data-testid="discovery-start-refused">{refused}</div>
				{/if}
			</div>
			<div class="divider my-2"></div>
			<div class="flex justify-end gap-2">
				<button class="btn btn-ghost inline-flex items-center" onclick={() => modals.close()}>
					<Cancel class="h-5 w-5" /><span>Cancel</span>
				</button>
				<button
					class="btn btn-primary inline-flex items-center"
					disabled={radioOff || alarming || starting}
					onclick={start}
				>
					<Start class="h-5 w-5" /><span>Start</span>
				</button>
			</div>
		</div>
	</div>
{/if}
