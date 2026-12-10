<script setup lang="ts">
import { Check, Copy } from '@lucide/vue'
import { useClipboard } from '@vueuse/core'
import { Button } from '@/components/ui/button'
import type { NetworkInfo } from '@/composables/useLanShare'

const props = defineProps<{ info: NetworkInfo }>()
const { t } = useI18n()
const { copy, copied, isSupported } = useClipboard({ source: () => props.info.lan_url || '' })
</script>

<template>
  <div class="space-y-4">
    <div class="flex items-center gap-2">
      <code class="flex-1 truncate rounded-md bg-muted px-3 py-2 text-center text-lg font-semibold tracking-wide">{{ info.lan_url }}</code>
      <Button v-if="isSupported" size="icon" variant="outline" :title="copied ? t('common.copied') : t('lanShare.copy')" :aria-label="t('lanShare.copy')" @click="copy()">
        <Check v-if="copied" class="size-4 text-success" />
        <Copy v-else class="size-4" />
      </Button>
    </div>
    <div v-if="info.lan_hostname_url" class="flex items-center gap-2">
      <code class="flex-1 truncate rounded-md bg-muted px-3 py-2 text-center text-sm text-muted-foreground">{{ info.lan_hostname_url }}</code>
      <Button v-if="isSupported" size="icon" variant="outline" :title="t('lanShare.copy')" :aria-label="t('lanShare.copy')" @click="copy(info.lan_hostname_url!)">
        <Copy class="size-4" />
      </Button>
    </div>
    <ul class="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
      <li><i18n-t scope="global" keypath="lanShare.tips.sameWifi"><template #em><strong>{{ t('lanShare.tips.sameWifiEm') }}</strong></template></i18n-t></li>
      <li><i18n-t scope="global" keypath="lanShare.tips.ownAccount"><template #em><strong>{{ t('lanShare.tips.ownAccountEm') }}</strong></template></i18n-t></li>
      <li><i18n-t scope="global" keypath="lanShare.tips.keepRunning"><template #em><strong>{{ t('lanShare.tips.keepRunningEm') }}</strong></template></i18n-t></li>
      <li>{{ t('lanShare.tips.ipChange') }}</li>
      <li v-if="info.lan_hostname_url">{{ t('lanShare.tips.hostnameAndroid') }}</li>
    </ul>
  </div>
</template>
