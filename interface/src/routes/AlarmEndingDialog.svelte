<script lang="ts">
	import { modals, type ModalProps } from 'svelte-modals';
	import { fly } from 'svelte/transition';
	import Cancel from '~icons/tabler/x';
	import BellOff from '~icons/tabler/bell-off';

	// provided by <Modals />

	interface Props extends ModalProps {
		title: string;
		onSubmit: (time: number) => void;
	}

	let { isOpen, title, onSubmit }: Props = $props();

	let AlarmBlockingTimesOptions = [
		{
			value: 0,
			text: `No blocking`
		},
		{
			value: 5 * 60,
			text: `5 minutes`
		},
		{
			value: 10 * 60,
			text: `10 minutes`
		},
		{
			value: 15 * 60,
			text: `15 minutes`
		},
		{
			value: 30 * 60,
			text: `30 minutes`
		},
		{
			value: 45 * 60,
			text: `45 minutes`
		},
		{
			value: 60 * 60,
			text: `60 minutes`
		}
	];

	let time = $state(0); // Default to no blocking time

	const titleId = `alarm-ending-title-${Math.random().toString(36).slice(2)}`;
</script>

{#if isOpen}
	<div
		role="dialog"
		aria-modal="true"
		aria-labelledby={titleId}
		class="pointer-events-none fixed inset-0 z-50 flex items-center justify-center p-4"
		transition:fly={{ y: 50 }}
	>
		<div
			class="rounded-box bg-base-100 shadow-secondary/30 pointer-events-auto flex max-h-full min-w-fit max-w-md flex-col justify-between overflow-y-auto overscroll-contain p-4 shadow-lg *:shrink-0 md:w-[28rem]"
		>
			<h2
				id={titleId}
				class="text-base-content flex items-center gap-2 text-start text-2xl font-bold"
			>
				<BellOff class="text-primary h-7 w-7 flex-shrink-0" />{title}
			</h2>
			<div class="divider my-2"></div>
			<form
				class="form-control text-base-content mb-1 w-full"
				onsubmit={(e) => {
					e.preventDefault();
					onSubmit(time);
				}}
				novalidate
			>
				<!-- "fieldset" as in the other forms: it sets the size of the field label -->
				<div class="fieldset py-0">
					<!-- whitespace-normal: the label may wrap - a label that does not would widen the dialog
					     beyond a phone screen (min-w-fit) -->
					<label class="label whitespace-normal" for="radioModuleModel"
						>Ignore the alarming smoke detectors for</label
					>
					<select class="select w-full" id="radioModuleModel" bind:value={time}>
						{#each AlarmBlockingTimesOptions as timeOption}
							<option value={timeOption.value}>
								{timeOption.text}
							</option>
						{/each}
					</select>
					{#if time > 0}
						<!-- w-0 min-w-full: wraps within the dialog instead of widening it -->
						<p class="mt-2 w-0 min-w-full text-sm opacity-80" data-testid="blocking-hint">
							Any other smoke detector alarms as usual. A blocked smoke detector that is still
							alarming when the time is up raises its alarm then.
						</p>
					{/if}
				</div>

				<div class="divider my-2"></div>
				<div class="flex justify-end gap-2">
					<button
						class="btn btn-neutral text-neutral-content inline-flex items-center"
						onclick={() => {
							modals.close(1);
						}}
						type="button"
					>
						<Cancel class="mr-2 h-5 w-5" />
						<span>Cancel</span>
					</button>
					<button class="btn btn-primary inline-flex items-center" type="submit">
						<BellOff class="mr-2 h-5 w-5" />
						<span>End alarms</span>
					</button>
				</div>
			</form>
		</div>
	</div>
{/if}
