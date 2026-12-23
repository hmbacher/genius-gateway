<script lang="ts">
	import { untrack } from 'svelte';
	import { modals, type ModalProps } from 'svelte-modals';
	import { focusTrap } from 'svelte-focus-trap';
	import { fly } from 'svelte/transition';
	import {
		choiceLines,
		clockText,
		lineTestsDuration,
		stepElapsedMs,
		type DiscoveryContext
	} from '$lib/genius/discovery';
	import ListCheck from '~icons/tabler/list-check';
	import Cancel from '~icons/tabler/x';
	import Start from '~icons/tabler/player-play';
	import Skip from '~icons/tabler/player-skip-forward';

	interface Props extends ModalProps {
		ctx: DiscoveryContext;
		/** Send the choice; resolves to the reason if the gateway refused */
		onChoose: (lines: number[]) => Promise<string | null>;
	}

	let { isOpen, ctx, onChoose }: Props = $props();

	const lines = $derived(choiceLines(ctx.discovery.responders ?? [], ctx.alarmLines, ctx.devices));

	// The registered alarm lines are chosen. The ones the Signal Probe found that are not
	// registered cannot be tested: the gateway sends for its own lines only. Until a line is
	// switched by hand it follows that rule - the alarm lines of the gateway may arrive after the
	// dialog opened.
	let chosen = $state<Record<number, boolean>>({});
	const touched = new Set<number>();
	$effect(() => {
		for (const line of lines) {
			untrack(() => {
				if (!touched.has(line.lineId) && chosen[line.lineId] !== line.registered)
					chosen[line.lineId] = line.registered;
			});
		}
	});
	const chosenIds = $derived(lines.filter((l) => l.registered && chosen[l.lineId]).map((l) => l.lineId));

	let now = $state(Date.now());
	$effect(() => {
		const timer = setInterval(() => (now = Date.now()), 500);
		return () => clearInterval(timer);
	});
	const leftMs = $derived(
		(ctx.discovery.stepMs ?? 0) - stepElapsedMs(ctx.discovery, ctx.receivedAt, now)
	);

	let sending = $state(false);
	let refused = $state<string | null>(null);

	async function choose(ids: number[]) {
		sending = true;
		refused = await onChoose(ids);
		sending = false;
		if (refused === null) modals.close();
	}

	const titleId = `discovery-choice-title-${Math.random().toString(36).slice(2)}`;
</script>

{#if isOpen}
	<div
		role="dialog"
		aria-modal="true"
		aria-labelledby={titleId}
		class="pointer-events-none fixed inset-0 z-50 flex items-center justify-center p-4"
		transition:fly={{ y: 50 }}
		use:focusTrap
		data-testid="discovery-choice"
	>
		<div
			class="rounded-box bg-base-100 shadow-secondary/30 pointer-events-auto flex max-h-[85vh] w-full max-w-lg flex-col p-4 shadow-lg"
		>
			<div class="flex items-start gap-2">
				<h2 id={titleId} class="text-base-content flex grow items-center gap-2 text-start text-2xl font-bold">
					<ListCheck class="text-primary h-7 w-7 flex-shrink-0" />Choose the alarm lines
				</h2>
				<button class="btn btn-ghost btn-sm btn-circle" aria-label="Close" onclick={() => modals.close()}>
					<Cancel class="h-5 w-5" />
				</button>
			</div>
			<p class="text-base-content/70 mt-1 text-sm">
				{ctx.discovery.responders?.length ?? 0} radio module{ctx.discovery.responders?.length === 1 ? '' : 's'}
				answered the Signal Probe. A line test makes every detector of its alarm line signal the test.
			</p>
			<div class="divider my-2"></div>

			<ul class="min-h-0 flex-1 space-y-2 overflow-y-auto" data-testid="discovery-choice-lines">
				{#each lines as line (line.lineId)}
					<li class="rounded-box bg-base-200 p-3" data-line={line.lineId}>
						<label class="flex items-start gap-3 {line.registered ? 'cursor-pointer' : ''}">
							{#if line.registered}
								<input
									type="checkbox"
									class="toggle toggle-primary mt-0.5 shrink-0"
									bind:checked={chosen[line.lineId]}
									onchange={() => touched.add(line.lineId)}
									aria-label={`Test ${line.name}`}
								/>
							{/if}
							<span class="min-w-0 grow">
								<span class="flex flex-wrap items-center gap-2 font-semibold">
									<span class="break-words">{line.name}</span>
									{#if !line.registered}<span class="badge badge-sm badge-warning">not registered</span>{/if}
								</span>
								<span class="text-base-content/60 block text-xs">
									{#if line.registered}
										{line.knownAnswered} of {line.detectors} detector{line.detectors === 1 ? '' : 's'}
										answered
										{#if line.answered > line.knownAnswered}
											· {line.answered - line.knownAnswered} not registered
										{/if}
									{:else}
										{line.answered} radio module{line.answered === 1 ? '' : 's'} answered
										{#if line.setting}· line setting {line.setting}{/if}
									{/if}
									{#if line.best !== null}· strongest {line.best} dBm{/if}
								</span>
							</span>
						</label>
						{#if !line.registered}
							<div class="text-base-content/60 mt-2 text-xs" data-testid="discovery-choice-not-registered">
								Not tested: the gateway tests its own alarm lines only. If this alarm line is yours, adopt
								it from the result of the discovery.
							</div>
						{/if}
					</li>
				{:else}
					<li class="text-base-content/60 p-3 text-sm">
						No radio module answered, and no alarm line is registered.
					</li>
				{/each}
			</ul>

			{#if refused}
				<div class="alert alert-error alert-soft mt-2 text-sm">{refused}</div>
			{/if}
			<div class="divider my-2"></div>
			<div class="text-base-content/70 mb-2 text-xs" data-testid="discovery-choice-summary">
				{#if chosenIds.length}
					{chosenIds.length} line test{chosenIds.length === 1 ? '' : 's'}, {lineTestsDuration(chosenIds.length)}.
				{/if}
				Choose within {clockText(leftMs)}.
			</div>
			<div class="flex flex-wrap justify-end gap-2">
				<button class="btn btn-ghost inline-flex items-center" disabled={sending} onclick={() => choose([])}>
					<Skip class="h-5 w-5" /><span>Skip line tests</span>
				</button>
				<button
					class="btn btn-primary inline-flex items-center"
					disabled={sending || chosenIds.length === 0}
					onclick={() => choose(chosenIds)}
				>
					<Start class="h-5 w-5" /><span>Start line tests</span>
				</button>
			</div>
		</div>
	</div>
{/if}
