export type Item = { text: string; line: number; gap: boolean }

export type Reading = {
  /** Shown while there is nothing to read yet, or when something failed. */
  note: string
  items: Item[]
  current: number
  playing: boolean
  finished: boolean
  status: string
  speed: number
  fraction: number
}

declare module 'claude-code' {
  interface PluginState {
    aloud: { reading: Shaped<Reading> }
  }
}
