import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { caseService } from '@/api/case-service'

const GRADES: Record<string, string> = {
  A: 'A · pienamente affidabile',
  B: 'B · di norma affidabile',
  C: 'C · abbastanza affidabile',
  D: 'D · di norma non affidabile',
  E: 'E · non affidabile',
  F: 'F · non valutata'
}

function sourceName(publisher: string, url: string): string {
  if (url.startsWith('upload:')) return `Documento «${url.slice(7)}»`
  if (url.startsWith('osiris:enricher/')) return `Raccolta ${url.slice(16).split('?')[0]}`
  return publisher || url
}

function entityLabel(entityId: string): string {
  const cut = entityId.indexOf(':')
  return cut === -1 ? entityId : entityId.slice(cut + 1)
}

// Osiris: le fonti del caso, con il grado di affidabilità che chi indaga
// assegna a ciascuna. Il grado compare nel rapporto accanto a ogni citazione.
export function CaseSources({ caseId, canRate }: { caseId: string; canRate: boolean }) {
  const queryClient = useQueryClient()
  const key = ['osiris-sources', caseId]
  const { data: sources } = useQuery({
    queryKey: key,
    queryFn: () => caseService.sources(caseId)
  })
  const rate = useMutation({
    mutationFn: ({ id, grade }: { id: string; grade: string }) =>
      caseService.rateSource(caseId, id, grade),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: key })
      queryClient.invalidateQueries({ queryKey: ['osiris-audit', caseId] })
    },
    onError: (e: Error) => toast.error(e.message)
  })

  if (!sources || sources.length === 0) {
    return <p className="text-xs text-muted-foreground">Nessuna fonte registrata.</p>
  }
  return (
    <ul className="max-h-72 space-y-2 overflow-auto text-xs">
      {sources.map((source) => (
        <li key={source.id} className="flex items-center justify-between gap-3">
          <div className="min-w-0">
            <div className="truncate text-foreground">
              {source.url.startsWith('https://') ? (
                <a className="underline" href={source.url} target="_blank" rel="noreferrer">
                  {sourceName(source.publisher, source.url)}
                </a>
              ) : (
                sourceName(source.publisher, source.url)
              )}
            </div>
            <div className="text-muted-foreground">
              {new Date(source.retrieved_at).toLocaleString('it-IT')}
              {source.sha256 && ` · copia ${source.sha256.slice(0, 12)}`}
            </div>
          </div>
          <select
            aria-label="Affidabilità della fonte"
            className="h-7 shrink-0 rounded-md border bg-transparent px-1 text-xs text-foreground"
            disabled={!canRate || rate.isPending}
            value={source.reliability}
            onChange={(e) => rate.mutate({ id: source.id, grade: e.target.value })}
          >
            {Object.entries(GRADES).map(([grade, label]) => (
              <option key={grade} value={grade}>
                {label}
              </option>
            ))}
          </select>
        </li>
      ))}
    </ul>
  )
}

// Osiris: ricerca di un testo tra i dati del caso e dentro le copie archiviate.
export function CaseSearch({ caseId }: { caseId: string }) {
  const [text, setText] = useState('')
  const [asked, setAsked] = useState('')
  const { data, isFetching } = useQuery({
    queryKey: ['osiris-search', caseId, asked],
    queryFn: () => caseService.search(caseId, asked),
    enabled: asked.length >= 2
  })

  return (
    <div>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          setAsked(text.trim())
        }}
      >
        <Input
          className="h-8 text-xs"
          placeholder="Cerca nei dati e nei documenti del caso (Invio)"
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
      </form>
      {asked.length >= 2 && !isFetching && data && (
        <div className="mt-2 max-h-72 space-y-3 overflow-auto text-xs">
          {data.assertions.length === 0 && data.passages.length === 0 && (
            <p className="text-muted-foreground">Nessun risultato per «{asked}».</p>
          )}
          {data.assertions.length > 0 && (
            <ul className="space-y-1">
              {data.assertions.map((row) => (
                <li key={row.id}>
                  <span className="text-foreground">{entityLabel(row.entity_id)}</span>{' '}
                  <span className="text-muted-foreground">
                    {row.prop}: {entityLabel(row.value)}
                    {row.note && ` (${row.note})`}
                  </span>
                </li>
              ))}
            </ul>
          )}
          {data.passages.length > 0 && (
            <ul className="space-y-1">
              {data.passages.map((hit, i) => (
                <li key={i}>
                  <span className="text-foreground">
                    {hit.source}, p. {hit.page}
                  </span>{' '}
                  <span className="text-muted-foreground">«{hit.snippet}»</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  )
}

// Moduli adatti a un ricontrollo periodico: interrogano una fonte che cambia
// nel tempo, senza chiavi e senza costi per chiamata.
const WATCHABLE = [
  ['domain_to_registration', 'registrazione del dominio (RDAP)'],
  ['domain_to_certificates', 'certificati del dominio (crt.sh)'],
  ['domain_to_archive', 'catture in archivio (Wayback)'],
  ['org_to_lei', 'registro LEI per nome (GLEIF)'],
  ['org_to_tenders', 'avvisi di gara UE (TED)'],
  ['org_to_news', 'articoli di stampa (GDELT)']
]

type CaseWatchesProps = {
  caseId: string
  canEdit: boolean
  sketches: { id: string; title: string }[]
}

// Osiris: entità ricontrollate ogni giorno finché il caso resta aperto. La
// prima esecuzione fa da riferimento; dalle successive si vedono le novità.
export function CaseWatches({ caseId, canEdit, sketches }: CaseWatchesProps) {
  const queryClient = useQueryClient()
  const key = ['osiris-watches', caseId]
  const [module, setModule] = useState(WATCHABLE[0][0])
  const [target, setTarget] = useState('')
  const [sketchId, setSketchId] = useState(sketches[0]?.id ?? '')
  const refresh = () => queryClient.invalidateQueries({ queryKey: key })

  const { data: watches } = useQuery({
    queryKey: key,
    queryFn: () => caseService.watches(caseId)
  })
  const add = useMutation({
    mutationFn: () => caseService.addWatch(caseId, sketchId, module, target),
    onSuccess: () => {
      setTarget('')
      refresh()
    },
    onError: (e: Error) => toast.error(e.message)
  })
  const remove = useMutation({
    mutationFn: (id: string) => caseService.removeWatch(caseId, id),
    onSuccess: refresh,
    onError: (e: Error) => toast.error(e.message)
  })
  const run = useMutation({
    mutationFn: (id: string) => caseService.runWatch(caseId, id),
    onSuccess: () => toast.success('Ricontrollo avviato: riaprire tra poco per l’esito.'),
    onError: (e: Error) => toast.error(e.message)
  })

  return (
    <div className="space-y-3 text-xs">
      {(watches ?? []).length === 0 && (
        <p className="text-muted-foreground">Nessuna entità sotto osservazione.</p>
      )}
      <ul className="space-y-2">
        {(watches ?? []).map((watch) => (
          <li key={watch.id}>
            <div className="flex items-center justify-between gap-3">
              <div className="min-w-0">
                <span className="text-foreground">{watch.target}</span>{' '}
                <span className="text-muted-foreground">
                  · {watch.module} ·{' '}
                  {watch.last_run_at
                    ? `ultimo controllo ${new Date(watch.last_run_at).toLocaleString('it-IT')}`
                    : 'mai controllata'}
                </span>
              </div>
              {canEdit && (
                <div className="flex shrink-0 gap-1">
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={run.isPending}
                    onClick={() => run.mutate(watch.id)}
                  >
                    Controlla ora
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={remove.isPending}
                    onClick={() => remove.mutate(watch.id)}
                  >
                    Rimuovi
                  </Button>
                </div>
              )}
            </div>
            {watch.last_error && (
              <div className="text-destructive">Ultimo errore: {watch.last_error}</div>
            )}
            {watch.changed_at && watch.last_changes.length > 0 && (
              <ul className="mt-1 space-y-0.5 border-l pl-2 text-muted-foreground">
                <li className="text-foreground">
                  Novità del {new Date(watch.changed_at).toLocaleDateString('it-IT')}
                </li>
                {watch.last_changes.map((change, i) => (
                  <li key={i}>
                    {entityLabel(change.entity)} · {change.prop}: {entityLabel(change.value)}
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
      {canEdit && sketches.length > 0 && (
        <form
          className="flex flex-wrap items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (target.trim() && sketchId) add.mutate()
          }}
        >
          <Input
            className="h-8 w-48 text-xs"
            placeholder="Dominio o nome da osservare"
            value={target}
            onChange={(e) => setTarget(e.target.value)}
          />
          <select
            aria-label="Modulo da rilanciare"
            className="h-8 rounded-md border bg-transparent px-2 text-xs text-foreground"
            value={module}
            onChange={(e) => setModule(e.target.value)}
          >
            {WATCHABLE.map(([name, label]) => (
              <option key={name} value={name}>
                {label}
              </option>
            ))}
          </select>
          <select
            aria-label="Sketch in cui scrivere i risultati"
            className="h-8 rounded-md border bg-transparent px-2 text-xs text-foreground"
            value={sketchId}
            onChange={(e) => setSketchId(e.target.value)}
          >
            {sketches.map((sketch) => (
              <option key={sketch.id} value={sketch.id}>
                {sketch.title}
              </option>
            ))}
          </select>
          <Button type="submit" size="sm" variant="outline" disabled={add.isPending}>
            Osserva
          </Button>
        </form>
      )}
      {canEdit && sketches.length === 0 && (
        <p className="text-muted-foreground">
          Per osservare un’entità serve almeno uno sketch in cui scrivere i risultati.
        </p>
      )}
    </div>
  )
}

const OBSERVATION: Record<string, string> = {
  lacuna: 'Lacuna',
  contraddizione: 'Contraddizione',
  pista: 'Pista'
}

// Osiris: un modello linguistico in locale legge le asserzioni del caso e
// propone lacune, contraddizioni e piste. Ogni osservazione mostra le
// asserzioni su cui poggia; quelle senza rinvio sono già state scartate.
export function CaseAssistant({ caseId, canAsk }: { caseId: string; canAsk: boolean }) {
  const [taskId, setTaskId] = useState<string | null>(null)
  const ask = useMutation({
    mutationFn: () => caseService.askAssistant(caseId),
    onSuccess: (task) => setTaskId(task.id),
    onError: (e: Error) => toast.error(e.message)
  })
  const { data: advice } = useQuery({
    queryKey: ['osiris-assistant', caseId, taskId],
    queryFn: () => caseService.readAssistant(caseId, taskId!),
    enabled: !!taskId,
    refetchInterval: (query) => (query.state.data?.ready ? false : 5000)
  })
  const waiting = !!taskId && !advice?.ready

  return (
    <div className="space-y-3 text-xs">
      <div className="flex items-center gap-3">
        {canAsk && (
          <Button
            size="sm"
            variant="outline"
            disabled={ask.isPending || waiting}
            onClick={() => ask.mutate()}
          >
            {waiting ? 'Il modello sta leggendo il caso…' : 'Chiedi all’assistente'}
          </Button>
        )}
        <span className="text-muted-foreground">
          Modello in locale: i dati non lasciano la macchina. Può richiedere alcuni minuti.
        </span>
      </div>
      {advice?.ready && advice.error && <p className="text-destructive">{advice.error}</p>}
      {advice?.ready && !advice.error && (
        <div className="space-y-3">
          {(advice.observations ?? []).length === 0 && (
            <p className="text-muted-foreground">
              Nessuna osservazione fondata sulle asserzioni del caso.
            </p>
          )}
          <ul className="space-y-3">
            {(advice.observations ?? []).map((item, i) => (
              <li key={i}>
                <div className="text-foreground">
                  <span className="font-medium">{OBSERVATION[item.kind] ?? item.kind}.</span>{' '}
                  {item.text}
                </div>
                <ul className="mt-1 space-y-0.5 border-l pl-2 text-muted-foreground">
                  {item.references.map((ref) => (
                    <li key={ref.id}>{ref.text}</li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
          <p className="text-muted-foreground">
            {advice.model} · {advice.considered} asserzioni lette
            {advice.truncated && ' (il caso ne ha di più)'}
            {(advice.discarded ?? 0) > 0 &&
              ` · ${advice.discarded} osservazioni scartate perché senza rinvio valido`}
            . Sono proposte di un modello, da verificare: non entrano nel caso.
          </p>
        </div>
      )}
    </div>
  )
}
