// The decoder of the acoustic readout (interface/src/lib/audio/tuner-worklet.js) outside a browser:
// its audio worklet processor is loaded as it is and fed in blocks of 128 samples, like a browser
// feeds it. Run with: node --test tests/native/test_acoustic_decoder.mjs
//
// A browser that cannot deliver the microphone in time puts silence into the sound - samples that
// are exactly zero - and goes on with the sound where it stopped. The tests here make sure that
// such silence is taken out again and that a readout survives it.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const WORKLET = path.join(HERE, '../../interface/src/lib/audio/tuner-worklet.js');
const SOUNDS = path.join(HERE, '../wav');
const BLOCK = 128; // what a browser hands to process() at a time
const SILENCE_10_MS = 441; // what Chrome puts in at 44100 Hz

/** The processor class of the worklet, and what its instances post to the page. */
function loadWorklet() {
	const posted = [];
	const context = vm.createContext({
		AudioWorkletProcessor: class {
			constructor() {
				this.port = { postMessage: (message) => posted.push(message) };
			}
		},
		registerProcessor: (name, processor) => {
			context.Processor = processor;
		},
		currentTime: 0,
		console
	});
	vm.runInContext(fs.readFileSync(WORKLET, 'utf8'), context, { filename: WORKLET });
	return { Processor: context.Processor, posted };
}

/** @param {Float32Array} stream */
function feed(processor, stream, until = () => false) {
	for (let at = 0; at + BLOCK <= stream.length && !until(); at += BLOCK) {
		processor.process([[stream.subarray(at, at + BLOCK)]]);
	}
}

/** What the decoding pipeline gets of a stream. */
function reachesThePipeline(stream) {
	const { Processor } = loadWorklet();
	const processor = new Processor({ processorOptions: { sampleRate: 44100 } });
	const got = [];
	processor.pipeline = { processBlock: (block) => got.push(...block) };
	feed(processor, stream);
	return got;
}

/** Sound without a single zero sample. */
function sound(length) {
	const out = new Float32Array(length);
	for (let i = 0; i < length; i++) out[i] = 0.1 + 0.5 * Math.abs(Math.sin(i * 0.37));
	return out;
}

/** @param {Float32Array} stream */
function withSilence(stream, at, length) {
	const out = new Float32Array(stream.length + length);
	out.set(stream.subarray(0, at), 0);
	out.set(stream.subarray(at), at + length);
	return out;
}

function samplesOf(file) {
	const bytes = fs.readFileSync(file);
	let at = 12;
	while (bytes.toString('ascii', at, at + 4) !== 'data') at += 8 + bytes.readUInt32LE(at + 4);
	const count = bytes.readUInt32LE(at + 4) / 2;
	const out = new Float32Array(count);
	for (let i = 0; i < count; i++) out[i] = bytes.readInt16LE(at + 8 + 2 * i) / 32768;
	return out;
}

/** What a readout of a stream ends with: 'frame', or the error the decoder reports. */
function readout(stream) {
	const { Processor, posted } = loadWorklet();
	const processor = new Processor({ processorOptions: { sampleRate: 44100 } });
	const result = () => posted.find((message) => message.type === 'frame' || message.type === 'error');
	feed(processor, stream, () => result() !== undefined);
	const message = result();
	return message === undefined ? 'nothing decoded' : message.type === 'frame' ? 'frame' : message.message;
}

/** A sound file played twice in a row, as the stream a microphone delivers. */
function playedTwice(samples) {
	const out = new Float32Array(2 * samples.length);
	out.set(samples, 0);
	out.set(samples, samples.length);
	return out;
}

const soundFiles = fs
	.readdirSync(SOUNDS)
	.filter((name) => name.endsWith('.wav'))
	.sort();

test('sound reaches the decoder as it came', () => {
	const stream = sound(10 * BLOCK);
	assert.deepEqual(reachesThePipeline(stream), [...stream]);
});

test('a few zero samples in a row are sound and are kept', () => {
	const stream = withSilence(sound(10 * BLOCK), 300, 31);
	assert.deepEqual(reachesThePipeline(stream), [...stream.subarray(0, 10 * BLOCK)]);
});

for (const length of [32, SILENCE_10_MS, 2 * SILENCE_10_MS, 1024]) {
	test(`silence of ${length} samples put into the sound is taken out`, () => {
		const clean = sound(20 * BLOCK);
		const got = reachesThePipeline(withSilence(clean, 300, length));
		assert.ok(got.length >= 10 * BLOCK, 'the sound after the silence reaches the decoder');
		assert.deepEqual(got, [...clean.subarray(0, got.length)]);
	});
}

test('there are sound files to read', () => {
	assert.ok(soundFiles.length >= 12, `${soundFiles.length} sound files in ${SOUNDS}`);
});

for (const name of soundFiles) {
	const samples = samplesOf(path.join(SOUNDS, name));

	test(`${name} is read`, () => {
		assert.equal(readout(playedTwice(samples)), 'frame');
	});

	test(`${name} is read with 10 ms of silence put in`, () => {
		for (const place of [0.2, 0.35, 0.5, 0.65, 0.8]) {
			const at = Math.floor(samples.length * place);
			assert.equal(
				readout(withSilence(playedTwice(samples), at, SILENCE_10_MS)),
				'frame',
				`silence at ${Math.round(place * 100)} % of the file`
			);
		}
	});

	test(`${name} is read with silence put in three times`, () => {
		let stream = playedTwice(samples);
		for (const place of [0.75, 0.5, 0.25]) {
			stream = withSilence(stream, Math.floor(samples.length * place), SILENCE_10_MS);
		}
		assert.equal(readout(stream), 'frame');
	});
}
