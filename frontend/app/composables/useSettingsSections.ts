import { visibleSettingsSections } from '@/lib/settingsSections'

export const useSettingsSections = () => {
  const { isAdmin, isManagerSomewhere, canViewActivityLogs } = usePermissions()
  const sections = computed(() => visibleSettingsSections({
    isAdmin: isAdmin.value,
    isManagerSomewhere: isManagerSomewhere.value,
    canViewActivityLogs: canViewActivityLogs.value,
  }))
  /** Where the settings back button returns to (last page outside /settings). */
  const returnTo = useState('settings-return-to', () => '/')
  /** AI provider settings: the global configuration for admins, personal models otherwise. */
  const aiSettingsPath = computed(() => (isAdmin.value ? '/settings/global-ai' : '/settings/my-ai'))
  return { sections, returnTo, aiSettingsPath }
}
