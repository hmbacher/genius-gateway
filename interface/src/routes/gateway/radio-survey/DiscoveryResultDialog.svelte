<script lang="ts">
	import { modals, type ModalProps } from 'svelte-modals';
	import { focusTrap } from 'svelte-focus-trap';
	import { fly } from 'svelte/transition';
	import { discoveryRunning, type SurveyModule } from '$lib/genius/radioSurvey';
	import {
		choiceLines,
		clockText,
		lineResult,
		lineStepText,
		outcomeText,
		type DiscoveryContext,
		type LineResult
	} from '$lib/genius/discovery';
	import ListDetails from '~icons/tabler/list-details';
	import Close from '~icons/tabler/x';
	import Add from '~icons/tabler/circle-plus';
	import Adopt from '~icons/tabler/shield-check';
	import Again from '~icons/tabler/reload';
	import Warning from '~icons/tabler/alert-triangle';

	interface Props extends ModalProps {
		ctx: DiscoveryContext;
		/** Add a radio module that was found as a smoke detector; resolves to true once saved */
		onAddDevice: (module: SurveyModule) => Promise<boolean>;
		/** Adopt an alarm line that was found; resolves to true once it is registered */
		onAddLine: (lineId: number) => Promise<boolean>;
		/** End a line test that is still on; resolves to the reason if it failed */
		onEndTest: (lineId: number) => Promise<string | null>;
		/** Test these alarm lines again; resolves to the reason if the gateway refused */
		onTestAgain: (lines: number[]) => Promise<string | null>;
	}

	let { isOpen, ctx, onAddDevice, onAddLine, onEndTest, onTestAgain }: Props = $props();

	const d = $derived(ctx.discovery);
	const results = $derived(
		ctx.model ? (d.lines ?? []).map((line) => lineResult(line, ctx.model!, ctx.alarmLines)) : []
	);
	const tested = $derived((d.lines ?? []).filter((l) => l.started).map((l) => l.line));
	// Alarm lines whose radio modules answered the Signal Probe and that are not registered: they
	// were not tested. Yours among them can be adopted from here.
	const others = $derived(
		choiceLines(d.responders ?? [], ctx.alarmLines, ctx.devices).filter((line) => !line.registered)
	);

	let busy = $state(false);
	let problem = $state<string | null>(null);

	/** The alarm line, if it is new, then its smoke detectors, one editor after the other; a closed editor ends it */
	async function addAll(result: LineResult) {
		busy = true;
		try {
			if (!lineRegistered(result.line.line)) {
				if (!(await onAddLine(result.line.line))) return;
			}
			const modules = [...result.found];
			for (const module of modules) {
				if (!(await onAddDevice(module))) return;
			}
		} finally {
			busy = false;
		}
	}

	function lineRegistered(lineId: number): boolean {
		return ctx.alarmLines.some((l) => l.id >>> 0 === lineId >>> 0 && l.registered);
	}

	async function act(action: () => Promise<string | null>, closeAfter = false) {
		busy = true;
		problem = await action();
		busy = false;
		if (problem === null && closeAfter) modals.close();
	}

	const titleId = `discovery-result-title-${Math.random().toString(36).slice(2)}`;
</script>

{#if isOpen}
	<div
		role="dialog"
		aria-modal="true"
		aria-labelledby={titleId}
		class="pointer-events-none fixed inset-0 z-50 flex items-center justify-center p-4"
		transition:fly={{ y: 50 }}
		use:focusTrap
		data-testid="discovery-result"
	>
		<div
			class="rounded-box bg-base-100 shadow-secondary/30 pointer-events-auto flex max-h-[85vh] w-full max-w-xl flex-col p-4 shadow-lg"
		>
			<h2 id={titleId} class="text-base-content flex items-center gap-2 text-start text-2xl font-bold">
				<ListDetails class="text-primary h-7 w-7 flex-shrink-0" />Result of the discovery
			</h2>
			<p class="text-base-content/70 mt-1 text-sm" data-testid="discovery-result-outcome">
				{outcomeText(d)}
				{#if d.withProbe}
					{d.responders?.length ?? 0} radio module{d.responders?.length === 1 ? '' : 's'} answered the Signal
					Probe.
				{/if}
			</p>
			<div class="divider my-2"></div>

			<div class="min-h-0 flex-1 space-y-3 overflow-y-auto text-sm">
				{#each results as result (result.line.line)}
					{@const line = result.line}
					{@const registered = lineRegistered(line.line)}
					{@const open = line.started && !line.endSent && line.testLeftMs !== 0 && !discoveryRunning(d)}
					<section class="rounded-box bg-base-200 space-y-2 p-3" data-testid="discovery-result-line" data-line={line.line}>
						<div class="flex flex-wrap items-center gap-2">
							<h3 class="font-semibold break-words">{result.name}</h3>
							{#if !registered}<span class="badge badge-sm badge-warning">not registered</span>{/if}
							<span
								class="badge badge-sm {line.step === 'done'
									? 'badge-success'
									: line.step === 'failed' || line.step === 'alarm'
										? 'badge-error'
										: 'badge-ghost'}">{lineStepText(line)}</span
							>
						</div>

						{#if line.started}
							<div class="text-base-content/70">
								{line.modules} detector{line.modules === 1 ? '' : 's'} of the line answered
								{#if line.others}
									· {line.others} radio module{line.others === 1 ? '' : 's'} of other installations answered
									them as well
								{/if}
							</div>
						{/if}

						{#if result.notHeard.length}
							<div class="text-warning" data-testid="discovery-result-not-heard">
								Not heard: {result.notHeard.map((m) => m.name).join(', ')}
							</div>
						{/if}
						{#if result.weak.length}
							<div class="text-base-content/70">
								{result.weak.length} weak spot{result.weak.length === 1 ? '' : 's'} - marked on the map
							</div>
						{/if}

						{#if !registered && line.started && line.modules > 0}
							<div class="text-base-content/70">
								If these detectors are yours, adopt the alarm line and add the detectors.
							</div>
						{/if}

						{#if result.found.length}
							<ul class="space-y-1" data-testid="discovery-result-found">
								{#each result.found as module (module.id)}
									<li class="bg-base-100 rounded-box flex items-center gap-2 px-2 py-1">
										<span class="grow font-mono">{module.sn}</span>
										{#if module.rssi !== null}
											<span class="text-base-content/60 text-xs">{module.rssi} dBm</span>
										{/if}
										<button class="btn btn-xs btn-primary" disabled={busy} onclick={() => onAddDevice(module)}>
											<Add class="h-3.5 w-3.5" /> Add
										</button>
									</li>
								{/each}
							</ul>
						{/if}

						<div class="flex flex-wrap gap-2">
							{#if !registered && line.started && line.modules > 0}
								<button class="btn btn-sm btn-primary" disabled={busy} onclick={() => onAddLine(line.line)}>
									<Adopt class="h-4 w-4" /> Adopt alarm line
								</button>
							{/if}
							{#if result.found.length > 1 || (result.found.length && !registered)}
								<button class="btn btn-sm btn-primary" disabled={busy} onclick={() => addAll(result)}>
									<Add class="h-4 w-4" />
									{registered ? `Add all ${result.found.length}` : `Adopt the alarm line and add its ${result.found.length}`}
								</button>
							{/if}
						</div>

						{#if open}
							<div class="alert alert-warning alert-soft flex flex-wrap items-center gap-2" data-testid="discovery-result-open">
								<Warning class="h-5 w-5 shrink-0" />
								<span class="grow">
									The line test was not ended. Its detectors signal it
									{line.testLeftMs !== undefined && line.testLeftMs > 0
										? `for up to ${clockText(line.testLeftMs)} min more`
										: 'until they end it by themselves'}.
								</span>
								<button
									class="btn btn-sm"
									disabled={busy || ctx.radioOff}
									onclick={() => act(() => onEndTest(line.line))}
								>
									<Close class="h-4 w-4" /> End the test now
								</button>
							</div>
						{/if}
					</section>
				{:else}
					<p class="text-base-content/70">No line test was run.</p>
				{/each}
				{#if others.length && !discoveryRunning(d)}
					<section class="rounded-box bg-base-200 space-y-2 p-3" data-testid="discovery-result-others">
						<h3 class="font-semibold">Alarm lines that are not registered</h3>
						<p class="text-base-content/70">
							Their radio modules answered the Signal Probe. They were not tested: the gateway tests its
							own alarm lines only. If one of them is yours, adopt it.
						</p>
						<ul class="space-y-1">
							{#each others as other (other.lineId)}
								<li class="bg-base-100 rounded-box flex flex-wrap items-center gap-2 px-2 py-1" data-line={other.lineId}>
									<span class="min-w-0 grow">
										<span class="break-words">{other.name}</span>
										<span class="text-base-content/60 block text-xs">
											{other.answered} radio module{other.answered === 1 ? '' : 's'} answered
											{#if other.setting}· line setting {other.setting}{/if}
											{#if other.best !== null}· strongest {other.best} dBm{/if}
										</span>
									</span>
									<button
										class="btn btn-xs btn-primary"
										disabled={busy || ctx.radioOff}
										onclick={() => onAddLine(other.lineId)}
									>
										<Adopt class="h-3.5 w-3.5" /> Adopt
									</button>
								</li>
							{/each}
						</ul>
					</section>
				{/if}
				{#if problem}
					<div class="alert alert-error alert-soft">{problem}</div>
				{/if}
			</div>

			<div class="divider my-2"></div>
			<div class="flex flex-wrap justify-end gap-2">
				{#if tested.length && !discoveryRunning(d)}
					<button
						class="btn btn-ghost inline-flex items-center"
						disabled={busy || ctx.radioOff}
						onclick={() => act(() => onTestAgain(tested), true)}
					>
						<Again class="h-5 w-5" /><span>Test again</span>
					</button>
				{/if}
				<button class="btn btn-primary inline-flex items-center" onclick={() => modals.close()}>
					<Close class="h-5 w-5" /><span>Close</span>
				</button>
			</div>
		</div>
	</div>
{/if}
