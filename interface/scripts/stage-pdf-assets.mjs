#!/usr/bin/env node
/**
 * Stage the files of the PDF report as static assets so they are served as
 * separate files instead of being inlined into the SvelteKit single bundle.
 *
 * pdfmake.min.js: node_modules/pdfmake/build/ - produced from the pdfmake
 *                 dependency on every build, so upgrades land automatically
 *                 with `npm update pdfmake`.
 * vfs_fonts.js:   pdf-fonts/ - pdfmake's Roboto without Greek and Cyrillic,
 *                 built once by scripts/subset-pdf-fonts.py and checked in.
 *                 pdfmake's own font file is more than twice the size.
 *
 * Destination: static/pdf/ (gitignored). Wired in via the `prebuild` npm script.
 *
 * See docs/development/frontend-bundles.md for the rationale.
 */

import { copyFileSync, mkdirSync, existsSync, readFileSync } from 'fs';
import { fileURLToPath } from 'url';
import { dirname, join } from 'path';

const __dir = dirname(fileURLToPath(import.meta.url));
const DEST_DIR = join(__dir, '..', 'static', 'pdf');

const FILES = [
	{ name: 'pdfmake.min.js', from: join(__dir, '..', 'node_modules', 'pdfmake', 'build') },
	{ name: 'vfs_fonts.js', from: join(__dir, '..', 'pdf-fonts') }
];

mkdirSync(DEST_DIR, { recursive: true });

for (const { name, from } of FILES) {
	const src = join(from, name);
	const dst = join(DEST_DIR, name);
	if (!existsSync(src)) {
		console.error(`[stage-pdf-assets] missing source ${src} - run npm install first.`);
		process.exit(1);
	}
	// Skip if the destination holds the same bytes. A time stamp does not tell:
	// a font file staged by an earlier version of this script is newer than a
	// source that was just checked out, and would stay.
	if (existsSync(dst) && readFileSync(dst).equals(readFileSync(src))) {
		continue;
	}
	copyFileSync(src, dst);
	console.log(`[stage-pdf-assets] staged ${name}`);
}
