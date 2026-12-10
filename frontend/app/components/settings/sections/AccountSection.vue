<script setup lang="ts">
import { toast } from 'vue-sonner'
import { Upload } from '@lucide/vue'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import { getApiErrorCodeMessage } from '@/lib/apiErrors'
import { useMedia } from '@/composables/useMedia'
import ChangePasswordDialog from '~/components/ChangePasswordDialog.vue'
import SettingsGroup from '~/components/settings/SettingsGroup.vue'
import SettingsRow from '~/components/settings/SettingsRow.vue'

const { t } = useI18n()
const { $api } = useNuxtApp()
const { user, fetchUser } = useAuth()
const { uploadUserMedia } = useMedia()

const uploading = ref(false)
const passwordOpen = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)

// Only the avatar is editable by the user; it is saved as soon as the upload finishes.
const onFileSelect = async (event: Event) => {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (!file.type.startsWith('image/')) {
    toast.error(t('profile.selectImage'))
    return
  }
  uploading.value = true
  try {
    const asset = await uploadUserMedia('avatar', file)
    await $api('/users/me', { method: 'PUT', body: { full_name: user.value?.full_name ?? '', avatar_url: asset.url } })
    await fetchUser()
    toast.success(t('profile.updated'))
  } catch (error: any) {
    toast.error(getApiErrorCodeMessage(error) || error.data?.detail || t('common.uploadFailed'))
  } finally {
    uploading.value = false
  }
}
</script>

<template>
  <div class="space-y-6">
    <SettingsGroup :footer="t('settings.account.nameHint')">
      <div class="flex items-center gap-4 px-3.5 py-3">
        <Avatar class="size-14">
          <AvatarImage :src="user?.avatar_url || ''" :alt="user?.username" />
          <AvatarFallback>{{ user?.username?.slice(0, 2).toUpperCase() }}</AvatarFallback>
        </Avatar>
        <div class="min-w-0 flex-1">
          <div class="truncate text-headline">{{ user?.full_name || user?.username }}</div>
          <div class="truncate text-footnote text-muted-foreground">{{ user?.username }}</div>
        </div>
        <Button variant="outline" size="sm" :disabled="uploading" @click="fileInput?.click()">
          <Spinner v-if="uploading" class="mr-1.5 size-4" /><Upload v-else class="mr-1.5 size-4" />{{ t('profile.uploadAvatar') }}
        </Button>
        <input ref="fileInput" type="file" accept="image/*" class="hidden" @change="onFileSelect">
      </div>
      <SettingsRow :label="t('profile.username')">
        <span class="text-callout text-muted-foreground">{{ user?.username }}</span>
      </SettingsRow>
      <SettingsRow :label="t('profile.fullName')">
        <span class="text-callout text-muted-foreground">{{ user?.full_name || '—' }}</span>
      </SettingsRow>
    </SettingsGroup>

    <SettingsGroup>
      <SettingsRow :label="t('changePassword.title')" :description="t('changePassword.description')">
        <Button variant="outline" size="sm" @click="passwordOpen = true">{{ t('settings.account.changePassword') }}</Button>
      </SettingsRow>
    </SettingsGroup>

    <ChangePasswordDialog v-model:open="passwordOpen" />
  </div>
</template>
