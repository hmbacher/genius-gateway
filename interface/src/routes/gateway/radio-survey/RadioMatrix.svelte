<script lang="ts">
	import {
		gatewayLink,
		ordered,
		passesAlarms,
		rssiClass,
		seenText,
		type SurveyLink,
		type SurveyView
	} from '$lib/genius/radioSurvey';
	import { WEAK_RING, lineColor } from '$lib/genius/radioSurveyDrawing';

	interface Props {
		view: SurveyView;
		selected: string | null;
		onSelect: (id: string | null) => void;
	}

	let { view, selected, onSelect }: Props = $props();

	const list = $derived(ordered(view));

	/** linked[row][column]: the radio link between the two modules - the same in both fields */
	const linked = $derived.by(() => {
		const table: Record<string, Record<string, SurveyLink>> = {};
		list.forEach((m) => (table[m.id] = {}));
		for (const link of view.links) {
			if (!passesAlarms(link)) continue;
			table[link.a][link.b] = link;
			table[link.b][link.a] = link;
		}
		return table;
	});

	/** misses[row][column]: when the module of the row reported the module of the column as missing */
	const misses = $derived.by(() => {
		const table: Record<string, Record<string, number>> = {};
		list.forEach((m) => (table[m.id] = {}));
		for (const link of view.links) {
			if (link.abMissing !== null) table[link.a][link.b] = link.abMissing;
			if (link.baMissing !== null) table[link.b][link.a] = link.baMissing;
		}
		return table;
	});

	const toggle = (id: string) => onSelect(id === selected ? null : id);
</script>

<div class="absolute inset-0 overflow-auto p-3">
	{#if list.length === 0}
		<p class="text-base-content/60 p-4 text-sm">No detectors to show.</p>
	{:else}
		<table class="matrix text-xs">
			<thead>
				<tr>
					<th></th>
					<th><div>Gateway</div></th>
					{#each list as column (column.id)}
						<th class:sel={column.id === selected}>
							<button type="button" onclick={() => toggle(column.id)}
								><div>
									<span class="line-dot" style="background-color: {lineColor(view, column) ?? 'transparent'}"></span
									>{column.name}
								</div></button
							>
						</th>
					{/each}
				</tr>
			</thead>
			<tbody>
				{#each list as row (row.id)}
					{@const value = gatewayLink(row)}
					{@const signal = value !== null ? rssiClass(value) : null}
					<tr class:sel={row.id === selected}>
						<th class="name" class:unknown={!row.known}>
							<button type="button" onclick={() => toggle(row.id)}
								><span
									class="line-dot"
									style="background-color: {lineColor(view, row) ?? 'transparent'}"
									data-testid="matrix-line-colour"
								></span>{row.name}</button
							>
							{#if row.alarm}
								<span class="text-error">(alarm)</span>
							{:else if row.faults.length}
								<span class="text-error" title={row.faults.join(', ')}>(fault)</span>
							{/if}
							{#if view.flagged[row.id]}
								<span title={view.flagged[row.id]} style="color: {WEAK_RING}">&#9650;</span>
							{/if}
						</th>
						<td
							class="gw"
							title={signal
								? `Gateway hears ${row.name} at ${row.rssi} dBm` +
									(row.gwRssi !== null ? `, ${row.name} hears the gateway at ${row.gwRssi} dBm` : '') +
									` (${signal.name})`
								: 'Not heard by the gateway'}
						>
							{#if signal}
								<span class="dot" style="background: {signal.color}"></span>{value}
							{:else}
								-
							{/if}
						</td>
						{#each list as column (column.id)}
							{#if column.id === row.id}
								<td class="self"></td>
							{:else}
								{@const link = linked[row.id][column.id]}
								{@const missed = misses[row.id][column.id]}
								{#if missed !== undefined}
									<td
										class="missing"
										title={`${row.name} reported ${column.name} as missing (${seenText(missed)})`}
										>&#10005;</td
									>
								{:else}
									<td
										class:yes={!!link}
										title={link
											? `Radio link between ${row.name} and ${column.name} - seen ${seenText(link.seen)}`
											: `No radio link known between ${row.name} and ${column.name}`}
									></td>
								{/if}
							{/if}
						{/each}
					</tr>
				{/each}
			</tbody>
		</table>
		<p class="text-base-content/60 mt-3 text-xs">
			A filled field: the detectors of its row and its column have a radio link. Red cross: the
			detector of the row reported the one of the column as missing.
		</p>
	{/if}
</div>

<style>
	/* The colour of the alarm line of a smoke detector, as on the map */
	.line-dot {
		display: inline-block;
		width: 0.55rem;
		height: 0.55rem;
		margin-right: 0.35rem;
		border-radius: 9999px;
		vertical-align: baseline;
	}
	table.matrix {
		--cell: #257de0; /* the blue of the smoke detectors on the map */
		border-collapse: separate;
		border-spacing: 2px;
	}
	@media (prefers-color-scheme: dark) {
		table.matrix {
			--cell: #4c9cf0;
		}
	}
	table.matrix th {
		font-weight: 500;
		text-align: left;
		white-space: nowrap;
		padding: 0 6px 0 0;
	}
	table.matrix th button {
		cursor: pointer;
		font: inherit;
		text-align: left;
	}
	table.matrix th.unknown button {
		font-style: italic;
		opacity: 0.7;
	}
	table.matrix thead th {
		vertical-align: bottom;
		padding: 0;
	}
	table.matrix thead th div {
		writing-mode: vertical-rl;
		transform: rotate(180deg);
		padding: 4px 0;
		max-height: 130px;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	table.matrix td {
		width: 22px;
		min-width: 22px;
		height: 22px;
		border-radius: 4px;
		background: color-mix(in oklab, var(--color-base-content) 10%, transparent);
		padding: 0;
	}
	table.matrix td.self {
		background: transparent;
	}
	table.matrix td.yes {
		background: var(--cell);
	}
	table.matrix td.missing {
		background: color-mix(in oklab, var(--color-error) 18%, transparent);
		box-shadow: inset 0 0 0 2px var(--color-error);
		color: var(--color-error);
		font-weight: 700;
		line-height: 22px;
		text-align: center;
	}
	table.matrix td.gw {
		width: auto;
		padding: 0 6px;
		background: transparent;
		text-align: right;
		white-space: nowrap;
		font-variant-numeric: tabular-nums;
	}
	table.matrix tr.sel th,
	table.matrix th.sel {
		font-weight: 700;
		text-decoration: underline;
	}
	.dot {
		display: inline-block;
		width: 9px;
		height: 9px;
		border-radius: 50%;
		margin-right: 5px;
	}
</style>
