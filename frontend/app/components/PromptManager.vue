<script setup lang="ts">
import { confirmAction } from '@/composables/useConfirm'
import { ref, onMounted } from 'vue'
import { Plus, Pencil, Trash2, Check, X } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { ScrollArea } from '@/components/ui/scroll-area'
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import ActionMenu from '@/components/ActionMenu.vue'
import ActionContextMenu from '@/components/ActionContextMenu.vue'
import type { MenuAction } from '@/composables/useActionMenu'

const { t } = useI18n()
const { $api } = useNuxtApp()

interface Prompt {
    id: number
    title: string
    content: string
}

const props = defineProps<{
    open: boolean
}>()

const emit = defineEmits(['update:open', 'select'])

const prompts = ref<Prompt[]>([])
const isLoading = ref(false)
const isEditing = ref(false)
const editingId = ref<number | null>(null)
const form = ref({
    title: '',
    content: ''
})

const fetchPrompts = async () => {
    try {
        isLoading.value = true
        prompts.value = await $api<Prompt[]>('/chat/prompts')
    } catch (e) {
        console.error('Failed to fetch prompts', e)
    } finally {
        isLoading.value = false
    }
}

const resetForm = () => {
    form.value = { title: '', content: '' }
    isEditing.value = false
    editingId.value = null
}

const startEdit = (prompt: Prompt) => {
    form.value = { title: prompt.title, content: prompt.content }
    editingId.value = prompt.id
    isEditing.value = true
}

const savePrompt = async () => {
    if (!form.value.title || !form.value.content) return

    try {
        if (editingId.value) {
            const updated = await $api<Prompt>(`/chat/prompts/${editingId.value}`, {
                method: 'PUT',
                body: form.value
            })
            const index = prompts.value.findIndex(p => p.id === editingId.value)
            if (index !== -1) prompts.value[index] = updated
        } else {
            const created = await $api<Prompt>('/chat/prompts', {
                method: 'POST',
                body: form.value
            })
            prompts.value.push(created)
        }
        resetForm()
    } catch (e) {
        console.error('Failed to save prompt', e)
    }
}

const deletePrompt = async (id: number) => {
    if (!await confirmAction({ title: t('prompts.manager.deleteConfirm'), confirmLabel: t('common.delete'), destructive: true })) return
    try {
        await $api(`/chat/prompts/${id}`, { method: 'DELETE' })
        prompts.value = prompts.value.filter(p => p.id !== id)
    } catch (e) {
        console.error('Failed to delete prompt', e)
    }
}

// 「⋯」与右键菜单共用。
const promptActions = (prompt: Prompt): MenuAction[] => [
    { key: 'edit', label: t('common.edit'), icon: Pencil, run: () => startEdit(prompt) },
    { key: 'delete', label: t('common.delete'), icon: Trash2, destructive: true, separatorBefore: true, run: () => deletePrompt(prompt.id) },
]

const selectPrompt = (content: string) => {
    emit('select', content)
    emit('update:open', false)
}

onMounted(() => {
    fetchPrompts()
})
</script>

<template>
    <Dialog :open="open" @update:open="$emit('update:open', $event)">
        <DialogContent class="sm:max-w-[800px] h-[600px] flex flex-col p-0 gap-0 overflow-hidden">
            <DialogHeader class="p-6 pb-2">
                <DialogTitle>{{ t('prompts.manager.title') }}</DialogTitle>
            </DialogHeader>
            
            <div class="flex-1 flex min-h-0">
                <!-- List -->
                <div class="w-1/3 border-r flex flex-col bg-muted/10">
                    <div class="p-4 border-b">
                        <Button shape="rect" class="w-full justify-start gap-2" variant="outline" @click="resetForm">
                            <Plus class="w-4 h-4" />
                            {{ t('prompts.manager.new') }}
                        </Button>
                    </div>
                    <ScrollArea class="flex-1">
                        <div class="flex flex-col gap-1 p-2">
                            <ActionContextMenu v-for="prompt in prompts" :key="prompt.id" :actions="promptActions(prompt)">
                            <div 
                                :class="[
                                    'p-3 rounded-md cursor-pointer transition-colors text-sm group relative border',
                                    editingId === prompt.id ? 'bg-accent border-primary' : 'hover:bg-accent/50 border-transparent'
                                ]"
                                @click="selectPrompt(prompt.content)"
                            >
                                <div class="font-medium truncate pr-7 mb-1">{{ prompt.title }}</div>
                                <div class="text-xs text-muted-foreground line-clamp-2">{{ prompt.content }}</div>
                                
                                <ActionMenu :actions="promptActions(prompt)" class="absolute right-1 top-1.5 [@media(hover:none)]:right-0 [@media(hover:none)]:top-0" />
                            </div>
                            </ActionContextMenu>
                        </div>
                    </ScrollArea>
                </div>

                <!-- Editor -->
                <div class="flex-1 flex flex-col p-6 gap-4 bg-background">
                    <div class="space-y-2">
                        <label class="text-sm font-medium">{{ t('prompts.manager.titleLabel') }}</label>
                        <Input v-model="form.title" :placeholder="t('prompts.manager.titlePlaceholder')" />
                    </div>
                    <div class="space-y-2 flex-1 flex flex-col min-h-0">
                        <label class="text-sm font-medium">{{ t('prompts.manager.contentLabel') }}</label>
                        <Textarea 
                            v-model="form.content" 
                            :placeholder="t('prompts.manager.contentPlaceholder')"
                            class="flex-1 resize-none font-mono text-sm"
                        />
                    </div>
                    <div class="flex justify-end gap-2 pt-2">
                        <Button v-if="isEditing" variant="ghost" @click="resetForm">{{ t('prompts.manager.cancelEdit') }}</Button>
                        <Button @click="savePrompt" :disabled="!form.title || !form.content">
                            {{ isEditing ? t('prompts.manager.saveChanges') : t('prompts.manager.add') }}
                        </Button>
                    </div>
                </div>
            </div>
        </DialogContent>
    </Dialog>
</template>
