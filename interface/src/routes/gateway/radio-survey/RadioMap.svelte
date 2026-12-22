<script lang="ts">
	import { onDestroy, onMount, untrack } from 'svelte';
	import type cytoscape from 'cytoscape';
	import type { Core, EventObject, NodeSingular } from 'cytoscape';
	import { GATEWAY_NODE, nodeTip, positions, type SurveyView } from '$lib/genius/radioSurvey';
	import {
		buildIcons,
		lineColors,
		currentPalette,
		mapElements,
		mapStyle,
		type MapPalette
	} from '$lib/genius/radioSurveyDrawing';
	import type { MapHighlight } from '$lib/genius/radioSurveyPlacement';

	interface Props {
		view: SurveyView;
		/** Node id of the selected smoke detector */
		selected: string | null;
		/** The arrangement cannot be changed by dragging */
		locked: boolean;
		/** Changes to show the whole map again */
		fitRequest: number;
		onSelect: (id: string | null) => void;
		/** A node was moved by hand: the places of all nodes on screen */
		onMoved: (places: Record<string, { x: number; y: number }>) => void;
		/** Where the selection is on the map now (null: nothing selected), also after zooming or moving */
		onHighlight?: (highlight: MapHighlight | null) => void;
	}

	let { view, selected, locked, fitRequest, onSelect, onMoved, onHighlight }: Props = $props();

	let container = $state<HTMLDivElement>();
	let frame = $state<HTMLDivElement>();
	let library = $state<typeof cytoscape>();
	let palette = $state<MapPalette>();
	let tip = $state({ show: false, text: '', x: 0, y: 0 });

	let cy: Core | null = null;

	// The graph library lives in `static/cytoscape/` (staged from node_modules by the `prebuild` npm
	// script) and is fetched with a classic <script> tag when the map is opened. An `import()` would
	// put its 440 KB into the single bundle every page loads. See docs/development/frontend-bundles.md.
	let libraryReady: Promise<typeof cytoscape> | null = null;
	function loadCytoscape(): Promise<typeof cytoscape> {
		libraryReady ??= new Promise((resolve, reject) => {
			const loaded = () => {
				const global = (window as unknown as { cytoscape?: typeof cytoscape }).cytoscape;
				if (global) resolve(global);
				else reject(new Error('The graph library did not start.'));
			};
			if ((window as unknown as { cytoscape?: unknown }).cytoscape) return loaded();
			const script = document.createElement('script');
			script.src = '/cytoscape/cytoscape.min.js';
			script.async = true;
			script.addEventListener('load', loaded);
			script.addEventListener('error', () => {
				libraryReady = null;
				reject(new Error('The graph library could not be loaded.'));
			});
			document.head.appendChild(script);
		});
		return libraryReady;
	}
	let loadError = $state(false);
	let shownNodes = '';
	let darkQuery: MediaQueryList | undefined;
	let sizeWatch: ResizeObserver | undefined;

	const readPalette = () => (palette = currentPalette(frame?.parentElement));

	onMount(async () => {
		readPalette();
		darkQuery = window.matchMedia('(prefers-color-scheme: dark)');
		darkQuery.addEventListener('change', readPalette);
		// The drawing follows its frame at once. The graph library notices a new size by itself, but only
		// after the size has been still for a moment: while the height is dragged the drawing would stay
		// as it was and reach over what is below it
		sizeWatch = new ResizeObserver(() => {
			if (!cy) return;
			cy.resize();
			drawNow(cy);
		});
		if (frame) sizeWatch.observe(frame);
		try {
			library = await loadCytoscape();
		} catch (error) {
			console.error(error);
			loadError = true;
		}
	});

	onDestroy(() => {
		clearTimeout(highlightTimer);
		darkQuery?.removeEventListener('change', readPalette);
		sizeWatch?.disconnect();
		cy?.destroy();
		cy = null;
	});

	/**
	 * Draws what the graph library has waiting, without waiting for its next frame. A new size empties
	 * its drawing at once, while it draws again one frame later: every step of a drag would show an
	 * empty map for a moment. Uses what the library does in its own frame (cytoscape 3.x); where that
	 * is not there, nothing happens and the library draws when it would have anyway.
	 */
	function drawNow(instance: Core) {
		type Renderer = {
			requestedFrame?: boolean;
			renderOptions?: unknown;
			render?: (options?: unknown) => void;
			beforeRenderCallbacks?: { fn: (willDraw: boolean, time: number) => void }[];
		};
		const inner = instance as unknown as { renderer?: () => Renderer; batching?: () => boolean };
		const renderer = inner.renderer?.();
		if (!renderer?.requestedFrame || typeof renderer.render !== 'function' || inner.batching?.()) return;
		try {
			renderer.requestedFrame = false;
			for (const step of renderer.beforeRenderCallbacks ?? []) step.fn(true, performance.now());
			renderer.render(renderer.renderOptions);
		} catch {
			renderer.requestedFrame = true; // left to the library's own frame
		}
	}

	function showTip(text: string, event?: MouseEvent) {
		if (!text || !event) return;
		tip = {
			show: true,
			text,
			x: Math.min(event.clientX + 14, window.innerWidth - 340),
			y: event.clientY + 16
		};
	}

	function applySelection(id: string | null) {
		if (!cy) return;
		cy.elements().removeClass('dim sel');
		const node = id ? cy.getElementById(id) : null;
		if (node && !node.empty()) {
			cy.elements().not(node.closedNeighborhood()).addClass('dim');
			node.addClass('sel');
		}
		reportHighlight();
	}

	let highlightTimer: ReturnType<typeof setTimeout> | undefined;

	/** Tell the page where the selected smoke detector, its links and their other ends are */
	function reportHighlight() {
		clearTimeout(highlightTimer);
		if (!onHighlight) return;
		const node = cy?.nodes('.sel');
		if (!cy || !container || !node || node.empty()) return onHighlight(null);
		const part = node.closedNeighborhood();
		onHighlight({
			width: container.clientWidth,
			height: container.clientHeight,
			boxes: part.nodes().map((n) => {
				const box = n.renderedBoundingBox({ includeLabels: true, includeOverlays: false });
				return { x1: box.x1, y1: box.y1, x2: box.x2, y2: box.y2, main: n.hasClass('sel') };
			}),
			lines: part.edges().map((edge) => {
				const from = edge.source().renderedPosition();
				const to = edge.target().renderedPosition();
				return { x1: from.x, y1: from.y, x2: to.x, y2: to.y };
			})
		});
	}

	/** While the map is zoomed, moved or a smoke detector is dragged: once it rests */
	function highlightChanged() {
		clearTimeout(highlightTimer);
		highlightTimer = setTimeout(reportHighlight, 200);
	}

	// Zoom and pan as the last fit left them. As long as nobody changed them, the map is fitted
	// again when its size changes - a narrower window then shows all of it, not a cut-off part.
	let fitted: { zoom: number; x: number; y: number } | null = null;

	/**
	 * Room added around the fitted map. What is fitted already reaches about 10 px past the signs:
	 * together some 20 px, enough to tell the map from its frame and not more, so that the smoke
	 * detectors are drawn as large as the frame allows.
	 */
	const FIT_MARGIN = 10;

	function fit(instance: Core) {
		instance.fit(undefined, FIT_MARGIN);
		fitted = { zoom: instance.zoom(), x: instance.pan().x, y: instance.pan().y };
	}

	function fitAgain(instance: Core) {
		if (!fitted || !container?.clientWidth || !container.clientHeight) return;
		const pan = instance.pan();
		const untouched =
			Math.abs(instance.zoom() - fitted.zoom) < 1e-6 &&
			Math.abs(pan.x - fitted.x) < 0.5 &&
			Math.abs(pan.y - fitted.y) < 0.5;
		if (untouched) fit(instance);
	}

	// The map is drawn anew whenever what it shows or the design changes
	$effect(() => {
		if (!library || !container || !palette) return;
		const current = view;
		const places = positions(current);
		const nodes = [GATEWAY_NODE, ...current.modules.map((m) => m.id)].join(',');
		// Zoom and pan are kept as long as the same smoke detectors are on screen
		const viewport = cy && nodes === shownNodes ? { zoom: cy.zoom(), pan: cy.pan() } : null;
		shownNodes = nodes;

		cy?.destroy();
		const instance = library({
			container,
			elements: mapElements(current, places),
			layout: { name: 'preset', fit: false },
			style: mapStyle(palette, buildIcons(palette), lineColors(current)),
			minZoom: 0.2,
			maxZoom: 3,
			autoungrabify: untrack(() => locked)
		});
		if (viewport) instance.viewport(viewport);
		else fit(instance);

		instance.on('tap', (event: EventObject) => {
			const target = event.target;
			const id = target === instance || !target.isNode() ? null : (target.id() as string);
			onSelect(id === GATEWAY_NODE ? null : id);
		});
		instance.on('dragfree', 'node', () => {
			const moved: Record<string, { x: number; y: number }> = {};
			instance.nodes().forEach((node: NodeSingular) => {
				const place = node.position();
				moved[node.id()] = { x: Math.round(place.x), y: Math.round(place.y) };
			});
			onMoved(moved);
		});
		instance.on('mouseover', 'node, edge', (event: EventObject) => {
			const target = event.target;
			showTip(
				target.isNode() ? nodeTip(current, target.id()) : (target.data('tip') as string),
				event.originalEvent as MouseEvent
			);
		});
		instance.on('mouseout', 'node, edge', () => (tip.show = false));
		instance.on('mousemove', 'node, edge', (event: EventObject) => {
			const mouse = event.originalEvent as MouseEvent;
			if (tip.show && mouse) {
				tip.x = Math.min(mouse.clientX + 14, window.innerWidth - 340);
				tip.y = mouse.clientY + 16;
			}
		});
		instance.on('pan zoom drag', () => (tip.show = false));
		instance.on('resize', () => fitAgain(instance));
		instance.on('pan zoom resize', highlightChanged);
		instance.on('position', 'node', highlightChanged);

		cy = instance;
		untrack(() => applySelection(selected));
	});

	$effect(() => {
		applySelection(selected);
	});

	$effect(() => {
		// Read first: with no map yet the effect would otherwise depend on nothing and never run again
		const fixed = locked;
		cy?.autoungrabify(fixed);
	});

	$effect(() => {
		if (fitRequest > 0 && cy) fit(cy);
	});
</script>

<!-- The frame takes the map out of the flow, as the matrix is: the drawing has a fixed width in
     pixels, and in the flow the card would grow with the window and never shrink again. The map
     itself is sized by height/width: the graph library sets `position: relative` on its container,
     which would undo a size given by `absolute inset-0` -->
<div bind:this={frame} class="absolute inset-0 overflow-hidden">
	<div bind:this={container} class="h-full w-full" role="img" aria-label="Radio map"></div>
</div>
{#if loadError}
	<p class="text-error absolute inset-0 p-6 text-sm">The map could not be loaded. The matrix shows the same data.</p>
{/if}

{#if tip.show}
	<div
		class="bg-neutral text-neutral-content pointer-events-none fixed z-50 max-w-xs rounded-md px-2 py-1 text-xs shadow"
		style="left: {tip.x}px; top: {tip.y}px"
	>
		{tip.text}
	</div>
{/if}
