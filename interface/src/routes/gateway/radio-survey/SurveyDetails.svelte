<script lang="ts">
	import {
		lineText,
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

	type Item = { name: string; old: boolean; seen: number };

	/** The links of the selected smoke detector, by direction */
	const groups = $derived.by(() => {
		const both: Item[] = [];
		const hearsOnly: Item[] = [];
		const heardOnly: Item[] = [];
		if (module) {
			for (const link of view.all) {
				if (link.a !== module.id && link.b !== module.id) continue;
				const other = view.byId[link.a === module.id ? link.b : link.a];
				const mine = link.a === module.id ? link.ab : link.ba;
				(link.both ? both : mine ? hearsOnly : heardOnly).push({
					name: other.name,
					old: link.old,
					seen: link.seen
				});
			}
		}
		const byName = (p: Item, q: Item) => p.name.localeCompare(q.name);
		return [
			{ title: 'Hear each other', items: both.sort(byName) },
			{ title: 'Hears only', items: hearsOnly.sort(byName) },
			{ title: 'Is heard only by', items: heardOnly.sort(byName) }
		];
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
	{#each groups as group (group.title)}
		<h4 class="text-base-content/60 mt-3 text-xs font-semibold tracking-wide uppercase">
			{group.title} ({group.items.length})
		</h4>
		{#if group.items.length}
			<ul class="list-disc pl-4">
				{#each group.items as item (item.name)}
					<li>
						{item.name}
						{#if item.old}<span class="text-base-content/60">(old, {seenText(item.seen)})</span>{/if}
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
