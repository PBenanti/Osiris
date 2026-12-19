import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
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
