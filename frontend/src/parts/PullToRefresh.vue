<template>
	<!-- Pull the top of a phone screen down to load it again. This lies over the screen, so nothing below it moves. -->
	<div ref="root" class="sticky top-0 z-10 h-0" role="status">
		<span
			class="absolute -top-12 start-1/2 -ms-[22px] flex size-11 items-center justify-center rounded-full border border-outline-gray-1 bg-surface-elevation-2 shadow-md"
			:class="{ 'transition-[transform,opacity] duration-200': !isPulling }"
			:style="{ transform: `translateY(${pull}px)`, opacity: Math.min(1, pull / 24) }"
			aria-hidden="true"
		>
			<Sprout class="size-7" is-small :grown="grown" :is-loading="isRefreshing" />
		</span>
		<span class="sr-only">{{ isRefreshing ? __("Loading") : "" }}</span>
	</div>
</template>

<script setup lang="ts">
import { toast } from "frappe-ui";
import { onMounted, ref, useTemplateRef } from "vue";

import { isOffline } from "@/data/api";
import { refresh } from "@/data/refresh";
import { __ } from "@/data/translate";
import Sprout from "@/parts/Sprout.vue";

/** The screen loads again when the finger lets go this far down, in px. The pull follows at half the speed of the finger. */
const READY = 64;
/** A finger that moved less than this, in px, can still turn into a scroll or a swipe. */
const UNDECIDED = 6;
/** The sprout stays for at least this long, in ms, so that a fast answer does not make it flash. */
const SHORTEST = 800;
/** And for at most this long, in ms, when no answer comes. */
const LONGEST = 10_000;
/** A finger in one of these moves its text. */
const TEXT = "input, textarea, select, [contenteditable]";

const root = useTemplateRef<HTMLElement>("root");
const pull = ref(0);
const grown = ref(0);
const isPulling = ref(false);
const isRefreshing = ref(false);
/** Where the finger came down. Copied, because Safari on an iPhone can move the Touch itself. */
let start: { x: number; y: number } | null = null;

onMounted(() => {
	const screen = root.value!.closest("main")!;
	screen.addEventListener("touchstart", begin, { passive: true });
	// Not passive: a pull keeps the browser from scrolling or bouncing the screen.
	screen.addEventListener("touchmove", move, { passive: false });
});

function begin(event: TouchEvent): void {
	const screen = event.currentTarget as HTMLElement;
	const touched = event.target as Element;
	const canPull = screen.scrollTop <= 0 && event.touches.length === 1 && !isRefreshing.value && !touched.closest(TEXT);
	start = canPull ? { x: event.touches[0].clientX, y: event.touches[0].clientY } : null;
	// Not on the screen: a touched element that leaves it during a pull is the only one that still hears the finger lift.
	touched.addEventListener("touchend", letGo);
	touched.addEventListener("touchcancel", letGo);
}

function move(event: TouchEvent): void {
	if (!start) return;
	const down = event.touches[0].clientY - start.y;
	const across = Math.abs(event.touches[0].clientX - start.x);
	if (!isPulling.value) {
		if (Math.max(Math.abs(down), across) < UNDECIDED) return;
		// Only a finger that goes down pulls.
		if (down <= across) {
			start = null;
			return;
		}
		isPulling.value = true;
	}
	if (event.cancelable) event.preventDefault();
	pull.value = Math.min(Math.max(down / 2, 0), READY * 1.25);
	grown.value = Math.min(pull.value / READY, 1);
}

async function letGo(): Promise<void> {
	start = null;
	if (!isPulling.value) return;
	isPulling.value = false;
	if (pull.value >= READY) await refreshScreen();
	pull.value = 0;
}

async function refreshScreen(): Promise<void> {
	isRefreshing.value = true;
	pull.value = READY;
	const [isLoaded] = await Promise.all([Promise.race([refresh().catch(() => false), wait(LONGEST)]), wait(SHORTEST)]);
	isRefreshing.value = false;
	// Without a signal, StatusLine.vue says so.
	if (!isLoaded && !isOffline.value) toast.error(__("Something went wrong. Please try again."));
}

const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));
</script>
