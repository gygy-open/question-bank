<script setup lang="ts">
import { Spinner } from '@/components/ui/spinner'
import { ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Sparkles, ArrowRight } from '@lucide/vue'
import {
  Card,
  CardHeader,
  CardTitle,
  CardDescription,
  CardContent,
  CardFooter,
} from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Button } from '@/components/ui/button'
import type { Subject } from '~/types'

definePageMeta({
  layout: 'empty',
})

const { t } = useI18n()
const { $api } = useNuxtApp()
const { refreshSubjects, setSubject, init, hasSubjects } = useSubjectContext()

const name = ref('')
const slug = ref('')
const description = ref('')
const slugTouched = ref(false)
const submitting = ref(false)

// 从名称生成 slug 建议（中文等非拉丁字符会被清空，此时需用户手填）
const suggestSlug = (v: string) =>
  v.trim().toLowerCase().replace(/\s+/g, '-').replace(/[^a-z0-9-]/g, '')

watch(name, (v) => {
  if (!slugTouched.value) slug.value = suggestSlug(v)
})

// 已经有学科则不该停留在引导页
onMounted(async () => {
  await init()
  if (hasSubjects.value) await navigateTo('/')
})

const submit = async () => {
  if (!name.value.trim()) {
    toast.error(t('onboarding.toast.nameRequired'))
    return
  }
  if (!slug.value.trim()) {
    toast.error(t('onboarding.toast.slugRequired'))
    return
  }
  submitting.value = true
  try {
    const created = await $api<Subject>('/subjects', {
      method: 'POST',
      body: {
        name: name.value.trim(),
        slug: slug.value.trim(),
        description: description.value.trim() || undefined,
        required_review_count: 1,
      },
    })
    await refreshSubjects()
    await setSubject(created.id)
    toast.success(t('onboarding.toast.created'))
    await navigateTo('/')
  } catch (e: any) {
    toast.error(e?.data?.detail || t('onboarding.toast.createFailed'))
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="flex min-h-screen w-full items-center justify-center bg-muted/40 px-4 py-8">
    <Card class="w-full sm:w-[520px]">
      <CardHeader class="space-y-1">
        <div class="flex justify-center mb-2">
          <div class="flex h-14 w-14 items-center justify-center rounded-2xl bg-tint-soft text-tint-soft-foreground">
            <Sparkles class="h-7 w-7" />
          </div>
        </div>
        <CardTitle class="text-2xl text-center">{{ t('onboarding.title') }}</CardTitle>
        <CardDescription class="text-center">
          {{ t('onboarding.description') }}
        </CardDescription>
      </CardHeader>

      <CardContent class="grid gap-4">
        <div class="grid gap-1.5">
          <Label>{{ t('onboarding.name') }}</Label>
          <Input v-model="name" :placeholder="t('onboarding.namePlaceholder')" @keyup.enter="submit" />
        </div>

        <div class="grid gap-1.5">
          <Label>{{ t('onboarding.slug') }}</Label>
          <Input
            v-model="slug"
            :placeholder="t('onboarding.slugPlaceholder')"
            @input="slugTouched = true"
            @keyup.enter="submit"
          />
          <p class="text-xs text-muted-foreground">
            {{ t('onboarding.slugHint') }}
          </p>
        </div>

        <div class="grid gap-1.5">
          <Label>{{ t('onboarding.descriptionLabel') }}<span class="text-muted-foreground font-normal">{{ t('onboarding.optional') }}</span></Label>
          <Input v-model="description" :placeholder="t('onboarding.descriptionPlaceholder')" @keyup.enter="submit" />
        </div>
      </CardContent>

      <CardFooter>
        <Button shape="rect" class="w-full" :disabled="submitting" @click="submit">
          <Spinner v-if="submitting" class="mr-2 h-4 w-4" />
          <template v-else>
            {{ t('onboarding.start') }}
            <ArrowRight class="ml-2 h-4 w-4" />
          </template>
        </Button>
      </CardFooter>
    </Card>
  </div>
</template>
