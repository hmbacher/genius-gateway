<script lang="ts">
	import SpinnerSmall from '$lib/components/SpinnerSmall.svelte';
	import {
		discoveryOver,
		discoveryRunning,
		openLineTest,
		type Discovery
	} from '$lib/genius/radioSurvey';
	import { alarmLineName, clockText, outcomeText, stepElapsedMs } from '$lib/genius/discovery';
	import type { AlarmLine } from '$lib/types/models';
	import Stop from '~icons/tabler/player-stop';
	import ListCheck from '~icons/tabler/list-check';
	import ListDetails from '~icons/tabler/list-details';
	import Close from '~icons/tabler/x';
	import Flame from '~icons/tabler/flame';

	interface Props {
		discovery: Discovery;
		/** When the gateway sent that state (Date.now()) */
		receivedAt: number;
		alarmLines: AlarmLine[];
		/** A request to the gateway is under way */
		busy: boolean;
		/** The radio is switched off: nothing can be sent */
		radioOff: boolean;
		onCancel: () => void;
		onChoose: () => void;
		onShowResult: () => void;
		onDismiss: () => void;
		onEndTest: (lineId: number) => void;
	}

	let {
		discovery: d,
		receivedAt,
		alarmLines,
		busy,
		radioOff,
		onCancel,
		onChoose,
		onShowResult,
		onDismiss,
		onEndTest
	}: Props = $props();

	let now = $state(Date.now());
	$effect(() => {
		if (!discoveryRunning(d)) return;
		const timer = setInterval(() => (now = Date.now()), 500);
		return () => clearInterval(timer);
	});

	const elapsed = $derived(stepElapsedMs(d, receivedAt, now));
	const stepMs = $derived(d.stepMs ?? 0);
	const percent = $derived(stepMs > 0 ? Math.min(100, (elapsed / stepMs) * 100) : 0);
	const left = $derived(Math.max(0, stepMs - elapsed));
	const lines = $derived(d.lines ?? []);
	const current = $derived(d.current !== undefined && d.current >= 0 ? lines[d.current] : undefined);
	const open = $derived(openLineTest(d));
</script>

{#if discoveryRunning(d)}
	<div
		class="alert {d.step === 'alarm-wait' ? 'alert-error' : 'alert-info'} alert-soft flex flex-col items-stretch gap-2"
		data-testid="discovery-bar"
		data-step={d.step}
	>
		<div class="flex flex-wrap items-center gap-3">
			{#if d.step === 'alarm-wait'}<Flame class="h-5 w-5 shrink-0" />{:else}<SpinnerSmall />{/if}
			<span class="grow" data-testid="discovery-bar-text">
				{#if d.step === 'probe'}
					Signal Probe - {clockText(left)} left · {d.responders?.length ?? 0} radio module{d.responders
						?.length === 1
						? ''
						: 's'} answered
				{:else if d.step === 'choose'}
					Choose the alarm lines to test - within {clockText(left)}
				{:else if d.step === 'lines' && current}
					Line test {(d.current ?? 0) + 1} of {lines.length}: "{alarmLineName(current.line, alarmLines)}" -
					{#if left > 0}{clockText(left)} left{:else}ending the test{/if}
					· {current.modules} smoke detector{current.modules === 1 ? '' : 's'} of the line
					{#if current.others}· {current.others} of other installations{/if}
				{:else if d.step === 'lines'}
					Starting the line test
				{:else if d.step === 'alarm-wait'}
					A smoke detector is alarming: the discovery stopped. The line test is ended once the alarm is
					over.
				{/if}
			</span>
			{#if d.step === 'choose'}
				<button class="btn btn-sm btn-primary" onclick={onChoose}>
					<ListCheck class="h-4 w-4" /> Choose alarm lines
				</button>
			{/if}
			{#if d.step !== 'alarm-wait'}
				<button class="btn btn-sm" disabled={busy} onclick={onCancel} data-testid="discovery-cancel">
					<Stop class="h-4 w-4" /> End
				</button>
			{/if}
		</div>
		{#if d.step !== 'alarm-wait' && stepMs > 0}
			<progress class="progress progress-primary w-full" value={percent} max="100"></progress>
		{/if}
	</div>
{:else if discoveryOver(d)}
	<div
		class="alert {open ? 'alert-warning' : 'alert-info'} alert-soft flex flex-wrap items-center gap-3"
		data-testid="discovery-bar"
		data-step={d.step}
	>
		<span class="grow" data-testid="discovery-bar-text">
			{outcomeText(d)}
			{#if open}
				The line test of "{alarmLineName(open.line, alarmLines)}" was not ended: its smoke detectors may still
				signal it.
			{/if}
		</span>
		{#if open}
			<button class="btn btn-sm" disabled={busy || radioOff} onclick={() => onEndTest(open.line)}>
				<Stop class="h-4 w-4" /> End the test now
			</button>
		{/if}
		<button class="btn btn-sm btn-primary" onclick={onShowResult}>
			<ListDetails class="h-4 w-4" /> Show result
		</button>
		<button class="btn btn-sm btn-ghost btn-circle" aria-label="Put the result away" onclick={onDismiss}>
			<Close class="h-4 w-4" />
		</button>
	</div>
{/if}
