/**
 * Copy text to the clipboard. Returns whether it was copied.
 *
 * navigator.clipboard exists in secure contexts only (https, localhost). The gateway is usually
 * opened over http, so the text is otherwise copied the old way: from a selected text field.
 */
export async function copyText(text: string): Promise<boolean> {
	if (navigator.clipboard && window.isSecureContext) {
		try {
			await navigator.clipboard.writeText(text);
			return true;
		} catch {
			// e.g. no permission - try the other way
		}
	}
	const area = document.createElement('textarea');
	area.value = text;
	area.setAttribute('readonly', '');
	area.style.position = 'fixed';
	area.style.top = '0';
	area.style.opacity = '0';
	document.body.appendChild(area);
	area.select();
	let copied = false;
	try {
		copied = document.execCommand('copy');
	} catch {
		copied = false;
	}
	document.body.removeChild(area);
	return copied;
}
