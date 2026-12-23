/** Log levels as the firmware numbers them (esp_log_level_t); 0 switches an output off. */
export const LOG_LEVELS = [
	{ value: 1, name: 'Error', letter: 'E' },
	{ value: 2, name: 'Warning', letter: 'W' },
	{ value: 3, name: 'Info', letter: 'I' },
	{ value: 4, name: 'Debug', letter: 'D' },
	{ value: 5, name: 'Verbose', letter: 'V' }
] as const;

export function logLevelName(level: number): string {
	return level === 0 ? 'Off' : (LOG_LEVELS.find((entry) => entry.value === level)?.name ?? '?');
}

export function logLevelLetter(level: number): string {
	return LOG_LEVELS.find((entry) => entry.value === level)?.letter ?? '?';
}
