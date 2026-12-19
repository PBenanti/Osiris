import { useQuery } from '@tanstack/react-query'
import { caseService } from '@/api/case-service'

const KIND_LABEL: Record<string, string> = {
  fact: 'fatto',
  inference: 'inferenza',
  hypothesis: 'ipotesi'
}

type ProvenanceProps = {
  investigationId: string
  nodeType: string
  nodeLabel: string
}

// Osiris: lo storico di un'entità, cioè ogni dato con la raccolta che lo sostiene.
export default function Provenance({ investigationId, nodeType, nodeLabel }: ProvenanceProps) {
  const entityId = `${nodeType.toLowerCase()}:${nodeLabel}`

  const { data: current, isLoading: loadingCase } = useQuery({
    queryKey: ['osiris-case', investigationId],
    queryFn: () => caseService.getByInvestigation(investigationId)
  })

  const { data: rows, isLoading: loadingRows } = useQuery({
    queryKey: ['osiris-assertions', current?.id, entityId],
    queryFn: () => caseService.assertions(current!.id, entityId),
    enabled: !!current
  })

  if (loadingCase || loadingRows) return null

  if (!current) {
    return <p className="text-xs text-muted-foreground">Questa indagine non ha un caso.</p>
  }

  if (!rows || rows.length === 0) {
    return (
      <p className="text-xs text-muted-foreground">
        Nessuna asserzione registrata: il nodo è stato inserito a mano, oppure prima dell’apertura
        del caso.
      </p>
    )
  }

  return (
    <ul className="space-y-3">
      {rows.map((row) => (
        <li key={row.id} className="text-xs">
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-muted-foreground">{row.prop}</span>
            <span className="shrink-0 text-muted-foreground">
              {KIND_LABEL[row.kind] ?? row.kind}
              {row.review === 'confirmed' && ' confermata'}
              {row.review === 'rejected' && ' scartata'}
            </span>
          </div>
          <div className="break-all text-foreground">{row.value}</div>
          {row.note && <div className="text-muted-foreground">{row.note}</div>}
          <div className="text-muted-foreground">
            {row.source_url?.startsWith('https://') ? (
              <a className="underline" href={row.source_url} target="_blank" rel="noreferrer">
                {row.source_publisher || 'fonte'}
              </a>
            ) : (
              row.source_publisher || 'fonte non indicata'
            )}{' '}
            · {new Date(row.collected_at).toLocaleString('it-IT')}
          </div>
        </li>
      ))}
    </ul>
  )
}
