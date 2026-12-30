import { atom, read, update } from 'claude-code'
import type { Child, EngineInterface, Register } from 'claude-code'

import type { Reading } from '../types'
import { visible, wrap } from './layout'

const PANE = 'aloud'
const EMPTY: Reading = {
  note: '',
  items: [],
  current: 0,
  playing: false,
  finished: false,
  status: '',
  speed: 1,
  fraction: 0,
}
const reading = atom({ plugin: 'aloud', key: 'reading' } as const, EMPTY, {
  shape: 'reading-1',
})
const FOR_LISTENING =
  'The answer to the next prompt will be read aloud by a speech program, sentence by ' +
  'sentence. Write the final answer for listening: plain, natural sentences in short ' +
  'paragraphs, with no headings, tables, code blocks, links, emoji or symbols that sound ' +
  'odd when spoken. Do not mention this, and do not run any speech command yourself.'

type Engine = EngineInterface

// The speech program, `say --headless`: alive from the first text until the pane closes.
let child: Child | undefined
// The /aloud prompt whose answer is awaited, and its turn once that has started.
let asked: { text: string; turnId?: string } | undefined

const stop = async ($: Engine) => {
  const old = child
  child = undefined
  asked = undefined
  // Closing its input lets it save the speed and clear up.
  if (old) await $.process.end({ token: old }).catch(() => {})
}

const reset = async ($: Engine) => {
  await stop($)
  await update($, reading, () => EMPTY)
}

const listen = async ($: Engine, token: Child) => {
  let rest = ''
  let errors = ''
  for (;;) {
    const piece = await $.process.read({ token })
    if ('exit' in piece) break
    if (!('text' in piece)) continue
    if (piece.stream === 'stderr') {
      errors = (errors + piece.text).slice(-300)
      continue
    }
    const lines = (rest + piece.text).split('\n')
    rest = lines.pop() ?? ''
    for (const line of lines) {
      const { type, ...fields } = JSON.parse(line)
      if (child !== token) continue
      if (type === 'items' || type === 'state') {
        await update($, reading, old => ({ ...old, note: '', ...fields }))
      }
    }
  }
  if (child !== token) return
  child = undefined
  await update($, reading, () => ({
    ...EMPTY,
    note: `The speech program stopped. ${errors.trim().split('\n').pop() ?? ''}`,
  }))
}

const send = async ($: Engine, message: { cmd: string; text?: string; index?: number }) => {
  if (!child) {
    const home = (await $.env.get('HOME')) ?? ''
    const { token } = await $.process.open({ argv: [`${home}/.local/bin/say`, '--headless'] })
    child = token
    void listen($, token).catch(() => {})
  }
  await $.process.send({ token: child, text: `${JSON.stringify(message)}\n` })
}

const speak = async ($: Engine, text: string) => {
  try {
    await send($, { cmd: 'text', text })
  } catch (error) {
    child = undefined
    await update($, reading, () => ({ ...EMPTY, note: `Could not start speech: ${String(error)}` }))
  }
}

const note = ($: Engine, text: string) => update($, reading, old => ({ ...old, note: text }))

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    // A reload ended the speech program, so what the pane showed is stale.
    await update($, reading, () => EMPTY)
    await $.command.register({
      name: 'aloud',
      description: "Ask something and hear the answer; alone, hear Claude's last answer",
      argumentHint: '[prompt]',
    })

    return next(e)
  })

  on('command.run', { command: 'aloud' }, async ($, e) => {
    const prompt = e.args.trim()
    if (prompt) {
      asked = { text: prompt }
      await note($, 'Waiting for the answer…')
      await $.ui.open({ id: PANE, title: 'Aloud', focus: true, rows: 14 })
      await $.prompt.submit({ text: prompt, asUser: true, consent: 'Typed /aloud with a prompt' })

      return { text: 'The answer will be read aloud.', context: [FOR_LISTENING] }
    }
    const rows = await $.session.messages()
    const last = rows.filter(row => row.role === 'assistant' && row.text.trim()).pop()
    if (!last) return { text: 'Nothing to read yet. Try /aloud followed by a question.' }
    await $.ui.open({ id: PANE, title: 'Aloud', focus: true, rows: 14 })
    await speak($, last.text)

    return { text: 'Reading the last answer aloud.' }
  })

  on('turn.start', async ($, e, next) => {
    if (asked && !asked.turnId && !e.agentId && e.text.includes(asked.text)) {
      asked.turnId = e.turnId
    }

    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    const done = await next(e)
    if (asked && asked.turnId === e.turnId && !e.agentId) {
      asked = undefined
      if (e.reason === 'answer' && e.answer.trim()) await speak($, e.answer)
      else await note($, 'There is no answer to read.')
    }

    return done
  })

  on('ui.close', async ($, e, next) => {
    const closed = await next(e)
    if (e.id === PANE) await reset($)

    return closed
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Button } = $.ui.resolve(e)
    const now = await read($, reading)
    const columns = Math.max(16, (e.props.bodyColumns ?? 60) - 2)
    const press = (cmd: string) => () => send($, { cmd })
    // The mod's own close does not raise its ui.close hook, so clear up here too.
    const close = async () => {
      await $.ui.close({ id: PANE })
      await reset($)
    }

    if (now.items.length === 0) {
      return (
        <Box flexDirection="column">
          <Text>{now.note || 'Type /aloud followed by a question.'}</Text>
          <Button key="close" plain hotkey="x" label="close" onPress={close} />
        </Box>
      )
    }

    const room = Math.max(3, (e.props.scroll?.bodyRows ?? 14) - 6)
    const rows = visible(wrap(now.items, columns), now.current, room)
    const filled = Math.round(now.fraction * columns)
    const main = now.finished ? 'again' : now.playing ? 'pause' : 'play'

    return (
      <Box flexDirection="column">
        <Box flexDirection="row" flexWrap="wrap" columnGap={3}>
          <Box flexDirection="row" columnGap={2}>
          <Button key="play" plain autoFocus hotkey="p" label={main} onPress={press('play-pause')} />
          <Button key="back" plain hotkey="b" label="back" onPress={press('previous')} />
          <Button key="next" plain hotkey="n" label="next" onPress={press('next')} />
          <Button key="close" plain hotkey="x" label="close" onPress={close} />
          </Box>
          <Box flexDirection="row" columnGap={2}>
          <Button key="slower" plain hotkey="-" label="slower" onPress={press('slower')} />
          <Text bold>{now.speed.toFixed(1)}×</Text>
          <Button key="faster" plain hotkey="+" label="faster" onPress={press('faster')} />
          </Box>
        </Box>
        <Text>
          <Text color="claude">{'━'.repeat(filled)}</Text>
          <Text dimColor>{'─'.repeat(columns - filled)}</Text>
        </Text>
        <Text dimColor>{now.note || now.status}</Text>
        <Text> </Text>
        {rows.map((row, at) => (
          <Box flexDirection="row">
            {row.length === 0 && <Text> </Text>}
            {row.map(piece => {
              const isCurrent = piece.index === now.current && !now.finished
              const isSpoken = now.finished || piece.index < now.current

              return (
                <Button
                  key={`phrase-${piece.index}-${at}`}
                  plain
                  onPress={() => send($, { cmd: 'goto', index: piece.index })}
                >
                  <Text bold={isCurrent} inverse={isCurrent} dimColor={isSpoken}>
                    {piece.text}
                  </Text>
                </Button>
              )
            })}
          </Box>
        ))}
      </Box>
    )
  })
}
