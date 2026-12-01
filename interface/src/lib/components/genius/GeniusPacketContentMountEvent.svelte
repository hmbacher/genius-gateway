<script lang="ts">
	import type { Packet } from '$lib/types/models';
	import GeniusPacketContentHeader from './GeniusPacketContentHeader.svelte';
	import GeniusPacketDataBlock from './GeniusPacketDataBlock.svelte';
	import GeniusPacketRawBytes from './GeniusPacketRawBytes.svelte';
	import { MOUNT_EVENT_MOUNTED, MOUNT_EVENT_DISMOUNTED } from '$lib/genius/status';
	import IconDismounted from '~icons/tabler/pinned-off';
	import IconMounted from '~icons/tabler/pin';

	// Mount event of an old FM Pro: byte 28 = 0x01 when its smoke detector was taken off its
	// base, 0x00 when it was put back, 0x02 "removed" (not seen on air yet).
	interface Props {
		packet: Packet;
		showDetails?: boolean;
	}

	let { packet, showDetails = true }: Props = $props();

	let event = $derived(packet.data[28]);
</script>

<GeniusPacketContentHeader {packet} {showDetails} />
<GeniusPacketRawBytes {showDetails} data={packet.data.subarray(24, 28)} />
<GeniusPacketDataBlock
	{showDetails}
	data={packet.data.subarray(28, 29)}
	endianess="big"
	details={{
		icon: event === MOUNT_EVENT_MOUNTED ? IconMounted : IconDismounted,
		text:
			event === MOUNT_EVENT_MOUNTED
				? 'On base'
				: event === MOUNT_EVENT_DISMOUNTED
					? 'Off base'
					: 'Removed',
		type: event === MOUNT_EVENT_MOUNTED ? 'status-cleared' : 'status-set'
	}}
/>
