import { memo } from 'react'
import { HelpCircle } from 'lucide-react'
import { Dialog, DialogContent, DialogTrigger } from '../ui/dialog'
import { Button } from '../ui/button'

const InfoDialog = () => {
  return (
    <>
      <Dialog>
        <DialogTrigger asChild>
          <div>
            <Button variant="ghost" size="sm" className="h-6 gap-1 text-xs">
              <HelpCircle className="h-3 w-3 opacity-60" />
            </Button>
          </div>
        </DialogTrigger>
        <DialogContent className="sm:max-w-2xl">
          <div className="p-2">
            <div className="p-2 text-sm space-y-4 overflow-y-auto max-h-[80vh]">
              <h2 className="text-base font-semibold flex items-center gap-2">Osiris</h2>
              <p>
                Osiris è una piattaforma d’indagine su fonti aperte: organizzazioni, infrastruttura
                digitale, documenti e media, persone nel loro ruolo pubblico, reti informative.
              </p>

              <h3 className="font-semibold">Come lavora</h3>
              <ul className="list-disc list-inside space-y-1">
                <li>
                  <strong>Ogni raccolta appartiene a un caso</strong>, con una finalità dichiarata e
                  una data di conservazione. Senza caso aperto non si raccoglie.
                </li>
                <li>
                  <strong>Ogni dato ha una fonte</strong>: ciò che un arricchitore scrive nel grafo
                  viene registrato come asserzione, con la raccolta che lo sostiene.
                </li>
                <li>
                  <strong>Ogni interrogazione resta a registro</strong>, in una catena che rivela le
                  alterazioni.
                </li>
                <li>
                  <strong>A scadenza i dati si cancellano</strong>: grafo, asserzioni, fonti e
                  copie. Resta il registro.
                </li>
              </ul>

              <p className="text-muted-foreground">
                Osiris è un’opera derivata di{' '}
                <a
                  className="underline"
                  href="https://github.com/reconurge/flowsint"
                  target="_blank"
                  rel="noreferrer"
                >
                  Flowsint
                </a>
                , distribuito con licenza Apache 2.0.
              </p>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </>
  )
}

export default memo(InfoDialog)
