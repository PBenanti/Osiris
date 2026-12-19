import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { caseService, type Assertion } from '@/api/case-service'

const RELATION: Record<string, string> = {
  POSSIBLY_SAME_AS: 'forse coincide con',
  TENDERED_IN: 'offerente in'
}

function label(entityId: string): string {
  const cut = entityId.indexOf(':')
  return cut === -1 ? entityId : entityId.slice(cut + 1)
}

function relation(prop: string): string {
  const name = prop.startsWith('rel:') ? prop.slice(4) : prop
  return RELATION[name] ?? name
}

type HypothesesProps = {
  caseId: string
  investigationId: string
  canReview: boolean
}

// Osiris: i legami proposti da una ricerca restano ipotesi finché chi indaga
// non li conferma o li scarta. L'esito va a registro e nel rapporto.
export function Hypotheses({ caseId, investigationId, canReview }: HypothesesProps) {
  const queryClient = useQueryClient()
  const key = ['osiris-hypotheses', caseId]
  const [notes, setNotes] = useState<Record<string, string>>({})

  const { data: pending } = useQuery({
    queryKey: key,
    queryFn: () => caseService.hypotheses(caseId, true)
  })

  const review = useMutation({
    mutationFn: ({ row, confirmed }: { row: Assertion; confirmed: boolean }) =>
      caseService.reviewHypothesis(caseId, row.id, confirmed, notes[row.id] ?? ''),
    onSuccess: (reviewed, { confirmed }) => {
      queryClient.invalidateQueries({ queryKey: key })
      queryClient.invalidateQueries({ queryKey: ['osiris-case', investigationId] })
      queryClient.invalidateQueries({ queryKey: ['osiris-audit', caseId] })
      const edges = reviewed.graph_changes ?? 0
      toast.success(
        (confirmed ? 'Ipotesi confermata.' : 'Ipotesi scartata.') +
          (edges > 0 ? ' Grafo aggiornato: ricaricare lo sketch per vederlo.' : '')
      )
    },
    onError: (e: Error) => toast.error(e.message)
  })

  if (!pending || pending.length === 0) return null

  return (
    <div className="mt-4 border-t pt-3">
      <h4 className="text-xs font-medium text-foreground">
        Ipotesi da vagliare ({pending.length})
      </h4>
      <ul className="mt-2 space-y-3">
        {pending.map((row) => (
          <li key={row.id} className="text-xs">
            <div className="text-foreground">
              {label(row.entity_id)}{' '}
              <span className="text-muted-foreground">{relation(row.prop)}</span> {label(row.value)}
            </div>
            <div className="text-muted-foreground">
              proposta da {row.source_publisher || 'fonte non indicata'}
            </div>
            {canReview && (
              <div className="mt-1 flex items-center gap-2">
                <Input
                  className="h-7 text-xs"
                  placeholder="Motivo (facoltativo)"
                  value={notes[row.id] ?? ''}
                  onChange={(e) => setNotes((all) => ({ ...all, [row.id]: e.target.value }))}
                />
                <Button
                  size="sm"
                  variant="outline"
                  disabled={review.isPending}
                  onClick={() => review.mutate({ row, confirmed: true })}
                >
                  Conferma
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={review.isPending}
                  onClick={() => review.mutate({ row, confirmed: false })}
                >
                  Scarta
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}
