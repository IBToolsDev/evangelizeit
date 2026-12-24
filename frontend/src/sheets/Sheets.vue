<template>
	<LogSheet />
	<AddSheet />
	<ShareSheet />
	<DoorSheet />
	<HelpSheet />
	<FollowUpSheet />
	<ContactSheet />
	<PaperCardSheet />
	<YouSheet />
	<SeesSheet />
	<EditSheet />
	<ReviewSheet />
	<SignInSheet />
	<ChurchSiteSheet />
</template>

<script setup lang="ts">
import { watch } from "vue";

import { getReply } from "@/data/replies";
import { closeSheet, sheet } from "@/ui";

import AddSheet from "./AddSheet.vue";
import ChurchSiteSheet from "./ChurchSiteSheet.vue";
import ContactSheet from "./ContactSheet.vue";
import DoorSheet from "./DoorSheet.vue";
import EditSheet from "./EditSheet.vue";
import FollowUpSheet from "./FollowUpSheet.vue";
import HelpSheet from "./HelpSheet.vue";
import LogSheet from "./LogSheet.vue";
import PaperCardSheet from "./PaperCardSheet.vue";
import ReviewSheet from "./ReviewSheet.vue";
import SeesSheet from "./SeesSheet.vue";
import ShareSheet from "./ShareSheet.vue";
import SignInSheet from "./SignInSheet.vue";
import YouSheet from "./YouSheet.vue";

// A friend can take their answer back while it is open here. Their details then go from the screen too.
watch(
	() => Boolean(sheet.open && sheet.reply && !getReply(sheet.reply.name)),
	(isGone) => isGone && closeSheet(),
);
</script>
