<script lang="ts">
	import {
		lineText,
		otherWayKnown,
		rssiClass,
		seenText,
		stateText,
		type SurveyView
	} from '$lib/genius/radioSurvey';
	import { WEAK_RING } from '$lib/genius/radioSurveyDrawing';

	interface Props {
		view: SurveyView;
		selected: string | null;
		/** Forget an unknown smoke detector (admin action) */
		onForget?: (id: string) => void;
	}

	let { view, selected, onForget }: Props = $props();

	const module = $derived(selected ? view.byId[selected] : undefined);
	const signal = $derived(module && module.rssi !== null ? rssiClass(module.rssi) : null);

	type Item = { name: string; note: string };

	/** The links of the selected smoke detector, by direction */
	const groups = $derived.by(() => {
		const both: Item[] = [];
		const hearsOnly: Item[] = [];
		const heardOnly: Item[] = [];
		const misses: Item[] = [];
		const missedBy: Item[] = [];
		if (module) {
			for (const link of view.all) {
				if (link.a !== module.id && link.b !== module.id) continue;
				const isA = link.a === module.id;
				const name = view.byId[isA ? link.b : link.a].name;
				const mine = isA ? link.ab : link.ba;
				const theirs = isA ? link.ba : link.ab;
				const myReport = isA ? link.abMissing : link.baMissing;
				const theirReport = isA ? link.baMissing : link.abMissing;
				if (myReport !== null) misses.push({ name, note: seenText(myReport) });
				if (theirReport !== null) missedBy.push({ name, note: seenText(theirReport) });
				if (link.both) both.push({ name, note: seenText(link.seen) });
				else if (mine || theirs) {
					// the other direction is not known unless the two asked each other or one reported the other
					const open = !link.missing && !otherWayKnown(link);
					(mine ? hearsOnly : heardOnly).push({
						name,
						note: seenText(link.seen) + (open ? ', other direction not known' : '')
					});
				}
			}
		}
		const byName = (p: Item, q: Item) => p.name.localeCompare(q.name);
		return [
			{ title: 'Hear each other', items: both.sort(byName), always: true },
			{ title: 'Hears only', items: hearsOnly.sort(byName), always: true },
			{ title: 'Is heard only by', items: heardOnly.sort(byName), always: true },
			{ title: 'Reported as missing', items: misses.sort(byName), always: false },
			{ title: 'Reported missing by', items: missedBy.sort(byName), always: false }
		].filter((group) => group.always || group.items.length);
	});
</script>

{#if !module}
	<h3 class="font-semibold">No smoke detector selected</h3>
	<p class="text-base-content/60">Select a smoke detector to see what it hears.</p>
{:else}
	<h3 class="font-semibold break-words">{module.name}</h3>
	<div class="text-base-content/60">
		Radio module {module.sn} · {lineText(view.model, module)}
		{#if !module.known}· not registered{/if}
	</div>
	<div class="mt-1">
		{#if signal}
			<span class="dot" style="background: {signal.color}"></span>Gateway hears it at {module.rssi} dBm
			({signal.name}{module.rssiTime > 0 ? ', ' + seenText(module.rssiTime) : ''})
		{:else}
			Not heard by the gateway
		{/if}
	</div>
	{#if stateText(module)}
		<div><span class="dot bg-error"></span>{stateText(module)}</div>
	{/if}
	{#if view.flagged[module.id]}
		<div class="mt-1">
			<span class="dot" style="background: {WEAK_RING}"></span>Weak spot: {view.flagged[module.id]}
		</div>
	{/if}
	{#if module.asked > 0 && !view.flagged[module.id]?.startsWith('Asked ')}
		<div class="text-base-content/60 mt-1">
			Asked {module.asked === 1 ? 'once' : `${module.asked} times`} who hears it in the last line test
		</div>
	{/if}
	{#each groups as group (group.title)}
		<h4 class="text-base-content/60 mt-3 text-xs font-semibold tracking-wide uppercase">
			{group.title} ({group.items.length})
		</h4>
		{#if group.items.length}
			<ul class="list-disc pl-4">
				{#each group.items as item (item.name)}
					<li>
						{item.name}
						<span class="text-base-content/60">({item.note})</span>
					</li>
				{/each}
			</ul>
		{:else}
			<span class="text-base-content/60">none</span>
		{/if}
	{/each}
	{#if !module.known && onForget}
		<button class="btn btn-sm btn-outline mt-4" onclick={() => onForget(module.id)}>
			Remove from the survey
		</button>
	{/if}
{/if}

<style>
	.dot {
		display: inline-block;
		width: 9px;
		height: 9px;
		border-radius: 50%;
		margin-right: 5px;
	}
</style>
