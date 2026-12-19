import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { Hypotheses } from './hypotheses'
import { CaseAssistant, CaseSearch, CaseSources, CaseWatches } from './case-tools'
import { caseService, type AuditEntry, type CaseCreate } from '@/api/case-service'

const MIN_PURPOSE = 20

function inDays(days: number): string {
  const d = new Date()
  d.setDate(d.getDate() + days)
  return d.toISOString().slice(0, 10)
}

function formatDate(value: string): string {
  return new Date(value).toLocaleDateString('it-IT')
}

function formatDateTime(value: string): string {
  return new Date(value).toLocaleString('it-IT')
}

const MENTION_LABEL: Record<string, string> = {
  organization: 'organizzazioni',
  domain: 'domini',
  ip: 'indirizzi IP',
  date: 'date'
}

function entityLabel(entityId: string): string {
  const cut = entityId.indexOf(':')
  return cut === -1 ? entityId : entityId.slice(cut + 1)
}

function count(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`
}

// Voce di registro in parole: che cosa è successo e su che cosa.
function describe(entry: AuditEntry): { what: string; detail: string } {
  switch (entry.action) {
    case 'open_case':
      return { what: 'Caso aperto', detail: entry.target }
    case 'close_case':
      return { what: 'Caso chiuso', detail: entry.target }
    case 'purge_case':
      return { what: 'Dati cancellati', detail: '' }
    case 'query':
      return { what: 'Interrogazione', detail: `${entry.module} su ${entry.target}` }
    case 'confirm_hypothesis':
      return { what: 'Ipotesi confermata', detail: entry.target }
    case 'reject_hypothesis':
      return { what: 'Ipotesi scartata', detail: entry.target }
    case 'rate_source':
      return { what: 'Fonte valutata', detail: entry.target }
    case 'advise':
      return { what: 'Assistente consultato', detail: entry.target }
    case 'add_watch':
      return { what: 'Osservazione avviata', detail: entry.target }
    case 'remove_watch':
      return { what: 'Osservazione rimossa', detail: entry.target }
    case 'watch_change':
      return { what: 'Novità da un ricontrollo', detail: entry.target }
    case 'add_source': {
      const enricher = entry.target.match(/^osiris:enricher\/([^?]+)/)
      return { what: 'Raccolta registrata', detail: enricher ? enricher[1] : entry.target }
    }
    default:
      return { what: entry.action, detail: entry.target }
  }
}

type CaseSectionProps = {
  investigationId: string
  title: string
  canEdit: boolean
  sketches?: { id: string; title: string }[]
}

// Osiris: la dichiarazione di finalità e scadenza che autorizza la raccolta.
// Senza un caso aperto l'API rifiuta ogni lancio di arricchitori e flussi.
export function CaseSection({ investigationId, title, canEdit, sketches = [] }: CaseSectionProps) {
  const queryClient = useQueryClient()
  const caseKey = ['osiris-case', investigationId]
  const [purpose, setPurpose] = useState('')
  const [scope, setScope] = useState('')
  const [retainUntil, setRetainUntil] = useState(inDays(90))
  const [showAudit, setShowAudit] = useState(false)
  const [showTimeline, setShowTimeline] = useState(false)
  const [showSources, setShowSources] = useState(false)
  const [showWatches, setShowWatches] = useState(false)
  const [showAssistant, setShowAssistant] = useState(false)
  const [sketchId, setSketchId] = useState('')
  const fileInput = useRef<HTMLInputElement>(null)

  const { data: current, isLoading } = useQuery({
    queryKey: caseKey,
    queryFn: () => caseService.getByInvestigation(investigationId)
  })

  const { data: audit } = useQuery({
    queryKey: ['osiris-audit', current?.id],
    queryFn: () => caseService.audit(current!.id),
    enabled: showAudit && !!current
  })

  const { data: events } = useQuery({
    queryKey: ['osiris-timeline', current?.id, current?.n_assertions],
    queryFn: () => caseService.timeline(current!.id),
    enabled: showTimeline && !!current
  })

  const openCase = useMutation({
    mutationFn: (body: CaseCreate) => caseService.open(investigationId, body),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: caseKey })
      toast.success('Caso aperto: la raccolta è autorizzata.')
    },
    onError: (e: Error) => toast.error(e.message)
  })

  const closeCase = useMutation({
    mutationFn: (caseId: string) => caseService.close(caseId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: caseKey })
      toast.success('Caso chiuso: la raccolta è sospesa.')
    },
    onError: (e: Error) => toast.error(e.message)
  })

  const upload = useMutation({
    mutationFn: (file: File) =>
      caseService.uploadDocument(current!.id, file, sketchId || undefined),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: caseKey })
      queryClient.invalidateQueries({ queryKey: ['osiris-audit', current?.id] })
      const found = Object.entries(result.counts)
        .map(([kind, n]) => `${n} ${MENTION_LABEL[kind] ?? kind}`)
        .join(', ')
      toast.success(
        `«${result.filename}» archiviato (${count(result.pages, 'pagina', 'pagine')}). ` +
          (found ? `Riconosciuti: ${found}.` : 'Nessuna entità riconosciuta.') +
          (Object.keys(result.metadata).length > 0
            ? ` Metadati letti: ${Object.keys(result.metadata).length}.`
            : '')
      )
    },
    onError: (e: Error) => toast.error(e.message)
  })

  const report = useMutation({
    mutationFn: () => caseService.downloadReport(current!.id, `Rapporto ${title}.docx`),
    onError: (e: Error) => toast.error(e.message)
  })

  if (isLoading) return null

  if (!current) {
    const ready = purpose.trim().length >= MIN_PURPOSE && retainUntil > inDays(0)
    return (
      <section className="rounded-lg border border-amber-500/40 bg-amber-500/5 p-4">
        <h3 className="text-sm font-medium text-foreground">Caso non dichiarato</h3>
        <p className="mt-1 text-xs text-muted-foreground">
          Finché l’indagine non ha una finalità e una scadenza, arricchitori e flussi non partono.
        </p>
        {canEdit && (
          <form
            className="mt-4 space-y-3"
            onSubmit={(e) => {
              e.preventDefault()
              openCase.mutate({ title, purpose, scope, retain_until: retainUntil })
            }}
          >
            <div className="space-y-1">
              <Label htmlFor="case-purpose">Finalità</Label>
              <Textarea
                id="case-purpose"
                value={purpose}
                onChange={(e) => setPurpose(e.target.value)}
                placeholder="Che cosa si vuole accertare, e perché."
                rows={3}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="case-scope">Perimetro (facoltativo)</Label>
              <Input
                id="case-scope"
                value={scope}
                onChange={(e) => setScope(e.target.value)}
                placeholder="Entità e fonti ammesse."
              />
            </div>
            <div className="flex items-end gap-3">
              <div className="space-y-1">
                <Label htmlFor="case-retain">Conservare fino al</Label>
                <Input
                  id="case-retain"
                  type="date"
                  value={retainUntil}
                  min={inDays(1)}
                  onChange={(e) => setRetainUntil(e.target.value)}
                />
              </div>
              <Button type="submit" size="sm" disabled={!ready || openCase.isPending}>
                Apri il caso
              </Button>
            </div>
          </form>
        )}
      </section>
    )
  }

  return (
    <section className="rounded-lg border p-4">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h3 className="text-sm font-medium text-foreground">
            Caso{' '}
            <span className={current.collectable ? 'text-emerald-600' : 'text-muted-foreground'}>
              {current.collectable
                ? 'aperto'
                : current.status === 'open'
                  ? 'scaduto'
                  : current.status === 'closed'
                    ? 'chiuso'
                    : 'cancellato'}
            </span>
          </h3>
          <p className="mt-1 text-sm text-foreground">{current.purpose}</p>
          {current.scope && (
            <p className="mt-1 text-xs text-muted-foreground">Perimetro: {current.scope}</p>
          )}
          <p className="mt-1 text-xs text-muted-foreground">
            Aperto il {formatDate(current.opened_at)} · conservazione fino al{' '}
            {formatDate(current.retain_until)}
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            {count(current.n_assertions, 'asserzione', 'asserzioni')} su{' '}
            {count(current.n_entities, 'entità', 'entità')}, da{' '}
            {count(current.n_sources, 'raccolta', 'raccolte')}
          </p>
        </div>
        <div className="flex max-w-md flex-wrap justify-end gap-2">
          <Button
            variant="ghost"
            size="sm"
            disabled={report.isPending}
            onClick={() => report.mutate()}
          >
            Rapporto DOCX
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setShowSources((v) => !v)}>
            {showSources ? 'Nascondi fonti' : 'Fonti'}
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setShowAssistant((v) => !v)}>
            {showAssistant ? 'Nascondi assistente' : 'Assistente'}
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setShowWatches((v) => !v)}>
            {showWatches ? 'Nascondi osservazioni' : 'Osservazioni'}
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setShowTimeline((v) => !v)}>
            {showTimeline ? 'Nascondi cronologia' : 'Cronologia'}
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setShowAudit((v) => !v)}>
            {showAudit ? 'Nascondi registro' : 'Registro'}
          </Button>
          {canEdit && current.status === 'open' && (
            <Button
              variant="outline"
              size="sm"
              disabled={closeCase.isPending}
              onClick={() => closeCase.mutate(current.id)}
            >
              Chiudi il caso
            </Button>
          )}
        </div>
      </div>
      {canEdit && current.collectable && (
        <div className="mt-4 flex flex-wrap items-center gap-2 border-t pt-3">
          <input
            ref={fileInput}
            type="file"
            accept=".pdf,.docx,.xlsx,.pptx,.txt,.md,.html,.htm,.jpg,.jpeg,.png,.tif,.tiff,.webp"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0]
              if (file) upload.mutate(file)
              e.target.value = ''
            }}
          />
          <Button
            variant="outline"
            size="sm"
            disabled={upload.isPending}
            onClick={() => fileInput.current?.click()}
          >
            {upload.isPending ? 'Lettura in corso…' : 'Carica un documento'}
          </Button>
          <select
            aria-label="Sketch in cui inserire le entità riconosciute"
            className="h-8 rounded-md border bg-transparent px-2 text-xs text-foreground"
            value={sketchId}
            onChange={(e) => setSketchId(e.target.value)}
          >
            <option value="">Solo archivio e asserzioni</option>
            {sketches.map((sketch) => (
              <option key={sketch.id} value={sketch.id}>
                Aggiungi anche allo sketch «{sketch.title}»
              </option>
            ))}
          </select>
          <span className="text-xs text-muted-foreground">
            PDF, Office, testo, HTML, immagini · max 25 MB
          </span>
        </div>
      )}
      <Hypotheses
        caseId={current.id}
        investigationId={investigationId}
        canReview={canEdit && current.collectable}
      />
      <div className="mt-4 border-t pt-3">
        <CaseSearch caseId={current.id} />
      </div>
      {showSources && (
        <div className="mt-4 border-t pt-3">
          <CaseSources caseId={current.id} canRate={canEdit && current.collectable} />
        </div>
      )}
      {showAssistant && (
        <div className="mt-4 border-t pt-3">
          <CaseAssistant caseId={current.id} canAsk={canEdit} />
        </div>
      )}
      {showWatches && (
        <div className="mt-4 border-t pt-3">
          <CaseWatches
            caseId={current.id}
            canEdit={canEdit && current.collectable}
            sketches={sketches}
          />
        </div>
      )}
      {showTimeline && (
        <div className="mt-4 border-t pt-3">
          {(events ?? []).length === 0 ? (
            <p className="text-xs text-muted-foreground">Nessun dato del caso porta una data.</p>
          ) : (
            <ul className="max-h-72 space-y-1 overflow-auto text-xs">
              {(events ?? []).map((event, i) => (
                <li key={i} className="flex gap-3 text-muted-foreground">
                  <span className="shrink-0 tabular-nums">{formatDate(event.day)}</span>
                  <span className="shrink-0 text-foreground">{entityLabel(event.entity_id)}</span>
                  <span className="truncate">
                    {event.what}
                    {event.kind === 'hypothesis' && ' (ipotesi)'}
                    {event.source && ` · ${event.source}`}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {showAudit && (
        <ul className="mt-4 max-h-64 space-y-1 overflow-auto border-t pt-3 text-xs">
          {(audit ?? []).map((entry) => {
            const { what, detail } = describe(entry)
            return (
              <li key={entry.seq} className="flex gap-3 text-muted-foreground">
                <span className="shrink-0 tabular-nums">{formatDateTime(entry.at)}</span>
                <span className="shrink-0 text-foreground">{what}</span>
                <span className="truncate">{detail}</span>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
