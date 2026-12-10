export interface NetworkInfo {
  lan_share: boolean
  port: number
  host_ip: string | null
  lan_url: string | null
  lan_hostname: string | null
  lan_hostname_url: string | null
}

// LAN sharing is toggled from the desktop tray; the web UI only reports its state.
export const useLanShare = () => {
  const info = useState<NetworkInfo | null>('lan-share-info', () => null)
  const { $api } = useNuxtApp()

  const refresh = async () => {
    try {
      info.value = await $api<NetworkInfo>('/system/network')
    } catch {
      // Optional information (e.g. not available on server installs); degrade silently.
      info.value = null
    }
  }

  const sharing = computed(() => !!info.value?.lan_share && !!info.value?.lan_url)
  return { info, sharing, refresh }
}
